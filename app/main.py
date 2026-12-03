"""Local-only prelabel MVP. No cloud calls unless APP_MODE=bedrock + explicit action."""
import io
import json
import logging
import os
import re
import sqlite3
import threading
import time
import uuid
import zipfile
from typing import Literal
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError, ReadTimeoutError
from dotenv import dotenv_values
from fastapi import FastAPI, HTTPException, UploadFile, File, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .label_config import LabelConfig, XMLInput, normalize_config, parse_config
from .domain import CLASSES, PROMPT_VERSION, canonical_image, digest, inference_image, labelstudio_task, make_prompt, parse_prediction, restore_boxes

ROOT = Path(__file__).resolve().parent.parent
TERMINAL = {'OK', 'HELD', 'PARSE_ERROR', 'VALIDATION_ERROR', 'API_ERROR', 'UNKNOWN', 'TRUNCATED', 'BLOCKED'}
GOOD = {'OK', 'HELD'}


class ReferenceInput(BaseModel):
    image_id: str = Field(pattern=r'^[0-9a-f]{64}$')
    label: str = Field(default='', max_length=80)
    description: str = Field(default='', max_length=2000)


class JobInput(BaseModel):
    image_ids: list[str] = Field(min_length=1, max_length=100)
    image_names: dict[str, str] = Field(default_factory=dict, max_length=100)
    model_key: str = Field(max_length=128)
    reference_id: str | None = None  # Compatibility with earlier clients.
    references: list[ReferenceInput] = Field(default_factory=list, max_length=19)
    label_config: LabelConfig | None = None
    instructions: str = Field(default="", max_length=12000)
    candidate_mode: Literal["conservative", "exploratory"] = "conservative"


class PromptPreviewInput(JobInput):
    image_ids: list[str] = Field(default_factory=list, max_length=100)
    model_key: str = Field(default='', max_length=128)


class Engine:
    def __init__(self, settings=None):
        env = dict(os.environ)
        env.update({key: value for key, value in dotenv_values(ROOT / '.env').items() if value is not None})
        env.update(settings or {})
        self.mode = env.get('APP_MODE', 'bedrock')
        if self.mode not in ('demo', 'bedrock'):
            raise ValueError('APP_MODE must be demo or bedrock')
        self.region = env.get('AWS_REGION', 'us-east-1')
        self.profile = env.get('AWS_PROFILE', '').strip()
        self.access_key = env.get('AWS_ACCESS_KEY_ID', '').strip()
        self.secret_key = env.get('AWS_SECRET_ACCESS_KEY', '').strip()
        self.session_token = env.get('AWS_SESSION_TOKEN', '').strip()
        self.ca_bundle = env.get('AWS_CA_BUNDLE', '').strip() or None
        self.definitions = env.get('CLASS_DEFINITIONS', '')
        self.max_batch = int(env.get('MAX_BATCH_IMAGES', 10))
        self.max_references = min(19, max(1, int(env.get('MAX_REFERENCE_IMAGES', 5))))
        self.max_upload = int(env.get('MAX_UPLOAD_MB', 10)) * 1024 * 1024
        self.max_pixels = int(env.get('MAX_IMAGE_PIXELS', 20000000))
        self.data = Path(env.get('DATA_DIR', 'data'))
        if not self.data.is_absolute():
            self.data = ROOT / self.data
        self.data.mkdir(parents=True, exist_ok=True)
        (self.data / 'images').mkdir(exist_ok=True)
        self.db_path = self.data / 'app.sqlite3'
        self.lock = threading.RLock()
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='prelabel')
        self.connection_checks = {}
        self.models = []
        defaults = {'max_output_tokens': int(env.get('MAX_OUTPUT_TOKENS', 4096)), 'max_image_side': int(env.get('MAX_IMAGE_SIDE', 4096)), 'max_image_bytes': int(env.get('MAX_MODEL_IMAGE_BYTES', 3000000))}
        if self.mode == 'demo':
            self.models = [dict(defaults, key='demo', display_name='DEMO · Test boxes', region='local', invoke_id='demo', enabled=True)]
        elif env.get('MODEL_CONFIG_PATH'):
            path = Path(env['MODEL_CONFIG_PATH'])
            if not path.is_absolute():
                path = ROOT / path
            self.models = [dict(defaults, **m) for m in json.loads(path.read_text())['models'] if m.get('enabled', True)]
        elif env.get('BEDROCK_MODEL_ID'):
            self.models = [dict(defaults, key='primary', display_name=env.get('BEDROCK_MODEL_NAME', 'Bedrock vision model'), region=self.region, invoke_id=env['BEDROCK_MODEL_ID'])]
        keys = set()
        for model in self.models:
            if model['key'] in keys:
                raise ValueError('Duplicate model key')
            keys.add(model['key'])
            if not model.get('region') or not model.get('invoke_id'):
                raise ValueError('Model region/invoke_id required')
            for limit in defaults:
                if type(model[limit]) is not int or model[limit] <= 0:
                    raise ValueError('Model limits must be positive integers')
        with self.connect() as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS images (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, cache_key TEXT UNIQUE NOT NULL, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, payload TEXT NOT NULL);''')
            for row in db.execute('SELECT id,payload FROM runs').fetchall():
                rec = json.loads(row['payload'])
                if rec['status'] in ('QUEUED', 'RUNNING'):
                    rec.update(status='UNKNOWN', error='The server restarted. The outcome of the previous job is unknown. Check the existing job status.')
                    db.execute('UPDATE runs SET payload=? WHERE id=?', (json.dumps(rec), row['id']))

    def connect(self):
        db = sqlite3.connect(self.db_path, timeout=20)
        db.row_factory = sqlite3.Row
        return db

    def get(self, table, key):
        # Keep identifiers literal; only values may enter bound parameters.
        if table not in ('images', 'runs', 'jobs'):
            raise ValueError('Unsupported record type.')
        with self.connect() as db:
            if table == 'images':
                row = db.execute('SELECT payload FROM images WHERE id=?', (key,)).fetchone()
            elif table == 'runs':
                row = db.execute('SELECT payload FROM runs WHERE id=?', (key,)).fetchone()
            else:
                row = db.execute('SELECT payload FROM jobs WHERE id=?', (key,)).fetchone()
        if not row:
            raise HTTPException(404, 'Item not found.')
        return json.loads(row['payload'])

    def save_run(self, rec):
        with self.lock, self.connect() as db:
            db.execute('UPDATE runs SET payload=? WHERE id=?', (json.dumps(rec, ensure_ascii=False), rec['id']))

    def image_path(self, image_id):
        if not re.fullmatch('[0-9a-f]{64}', image_id):
            raise HTTPException(404, 'Invalid image ID.')
        return self.data / 'images' / (image_id + '.png')

    def store_image(self, data, name):
        normalized, width, height = canonical_image(data, self.max_pixels)
        image_id = digest(normalized)
        path = self.image_path(image_id)
        with self.lock:
            if not path.exists():
                path.write_bytes(normalized)
            rec = {'id': image_id, 'name': Path(name or 'image.png').name[:180], 'width': width, 'height': height,
                   'bytes': len(normalized), 'url': f'/api/images/{image_id}'}
            with self.connect() as db:
                db.execute('INSERT OR IGNORE INTO images VALUES (?,?)', (image_id, json.dumps(rec)))
        return rec  # Keep the filename from this upload, even when pixels already exist.

    def model(self, key):
        model = next((m for m in self.models if m['key'] == key), None)
        if not model:
            raise HTTPException(400, 'Select a model allowed by the server.')
        mid = model['invoke_id']
        if any(s in mid.upper() for s in ['REPLACE_', '<', '>']):
            raise HTTPException(400, 'Set a valid model ID or inference profile ID and restart the server.')
        return model

    def session(self, region):
        args = {'region_name': region}
        if self.access_key or self.secret_key or self.session_token:
            if not self.access_key or not self.secret_key:
                raise ValueError('Set both AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY.')
            args.update(aws_access_key_id=self.access_key, aws_secret_access_key=self.secret_key, aws_session_token=self.session_token or None)
        elif self.profile:
            args['profile_name'] = self.profile
        return boto3.Session(**args)

    def submit(self, req):
        model = self.model(req.model_key)
        ids = list(dict.fromkeys(req.image_ids))
        if len(ids) > self.max_batch:
            raise HTTPException(400, f'You can process up to {self.max_batch} images at a time.')
        images = [self.get('images', image_id) for image_id in ids]
        names = {im['id']: Path(req.image_names.get(im['id'], im['name']).replace('\\', '/')).name[:180] or 'image.png' for im in images}
        try:
            config = normalize_config(req.label_config)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        references = self.references(req, config)
        definitions = self.definitions
        if self.mode == 'bedrock' and not (references or definitions.strip() or req.instructions.strip() or any(label['description'].strip() for label in config['labels'])):
            raise HTTPException(400, 'Live inference requires label descriptions, additional instructions, reference images, or approved CLASS_DEFINITIONS.')
        queued, run_ids, reused = [], [], 0
        with self.lock, self.connect() as db:
            for image in images:
                signature = {'image': image['id'], 'model': model, 'mode': self.mode, 'references': references,
                             'definitions': definitions, 'label_config': config, 'instructions': req.instructions, 'prompt': make_prompt(1, 1, definitions, config, req.instructions, references, req.candidate_mode), 'preprocessing': 'exif-rgb-png-thumbnail-v1', 'schema': 3}
                cache_key = digest(json.dumps(signature, sort_keys=True).encode())
                row = db.execute('SELECT id FROM runs WHERE cache_key=?', (cache_key,)).fetchone()
                if row:
                    run_ids.append(row['id'])
                    reused += 1
                    continue
                rec = {'id': uuid.uuid4().hex, 'image_id': image['id'], 'name': names[image['id']], 'width': image['width'], 'height': image['height'],
                       'model_key': model['key'], 'model_id': model['invoke_id'], 'region': model['region'], 'mode': self.mode,
                       'references': references, 'candidate_mode': req.candidate_mode, 'label_config': config, 'instructions': req.instructions, 'definitions': definitions, 'label_config_sha256': digest(json.dumps(config, sort_keys=True).encode()), 'status': 'QUEUED', 'detections': [], 'hold': None, 'note': '', 'created_at': time.time()}
                db.execute('INSERT INTO runs VALUES (?,?,?)', (rec['id'], cache_key, json.dumps(rec)))
                run_ids.append(rec['id'])
                queued.append((rec, model))
            job = {'id': uuid.uuid4().hex, 'run_ids': run_ids, 'image_names': names, 'reused': reused, 'created_at': time.time()}
            db.execute('INSERT INTO jobs VALUES (?,?)', (job['id'], json.dumps(job)))
        for rec, model in queued:
            self.pool.submit(self.process, rec, model)
        return job

    def references(self, req, config):
        references = [r.model_dump() for r in req.references]
        if req.reference_id and not any(r['image_id'] == req.reference_id for r in references):
            references.append({'image_id': req.reference_id, 'label': '', 'description': ''})
        if len(references) > self.max_references:
            raise HTTPException(400, f'You can add up to {self.max_references} reference images.')
        names = {label['name'] for label in config['labels']}
        seen = set()
        for ref in references:
            self.get('images', ref['image_id'])
            ref['label'] = ref['label'].strip()
            if ref['image_id'] in seen:
                raise HTTPException(400, 'The same reference image was added more than once.')
            seen.add(ref['image_id'])
            if ref['label'] and ref['label'] not in names:
                raise HTTPException(400, 'Reference image labels must match the current label list.')
        return references

    def invoke(self, model, image, references, prompt):
        client = self.session(model['region']).client('bedrock-runtime', verify=self.ca_bundle, config=Config(connect_timeout=10, read_timeout=300, retries={'mode': 'standard', 'total_max_attempts': 1}))
        content = []
        for index, reference in enumerate(references, 1):
            content += [{'text': f'REFERENCE {index}: analyze this example image to understand the label criteria. Not the target.'}, {'image': {'format': 'png', 'source': {'bytes': reference}}}]
        content += [{'text': 'TARGET image:'}, {'image': {'format': 'png', 'source': {'bytes': image}}}, {'text': prompt}]
        return client.converse(modelId=model['invoke_id'], messages=[{'role': 'user', 'content': content}], inferenceConfig={'maxTokens': model['max_output_tokens']})

    def process(self, rec, model):
        rec['status'] = 'RUNNING'
        self.save_run(rec)
        started = time.monotonic()
        attempted = False
        try:
            data, w, h = inference_image(self.image_path(rec['image_id']).read_bytes(), model['max_image_side'], model['max_image_bytes'])
            reference_specs = rec.get('references', [])
            references = [inference_image(self.image_path(ref['image_id']).read_bytes(), model['max_image_side'], model['max_image_bytes'])[0] for ref in reference_specs]
            config = rec.get('label_config') or normalize_config()
            prompt = make_prompt(w, h, rec.get('definitions', ''), config, rec.get('instructions', ''), reference_specs, rec.get('candidate_mode', 'conservative'))
            # Reserve headroom for JSON/base64 encoding and reject oversized combined requests before AWS.
            if sum((len(blob) + 2) // 3 * 4 for blob in [data, *references]) + len(prompt.encode()) > 24000000:
                raise ValueError('Combined image payload too large')
            rec.update(inference_width=w, inference_height=h, inference_sha256=digest(data), reference_sha256=[digest(ref) for ref in references],
                       prompt_sha256=digest(prompt.encode()), prompt_text=prompt, prompt_version=PROMPT_VERSION, max_output_tokens=model['max_output_tokens'])
            if self.mode == 'demo':
                text = json.dumps({'detections': [{'class': config['labels'][0]['name'], 'bbox': [w*.18, h*.2, w*.48, h*.52]}], 'hold': True,
                                   'note': 'DEMO: These are fixed test boxes, not actual image analysis. Do not use them to assess quality.'}, ensure_ascii=False)
                response = {'output': {'message': {'content': [{'text': text}]}}, 'stopReason': 'end_turn', 'usage': {}}
            else:
                attempted = True
                response = self.invoke(model, data, references, prompt)
            text = ''.join(b.get('text', '') for b in response.get('output', {}).get('message', {}).get('content', []))
            rec.update(raw_text=text, raw_response=response, usage=response.get('usage', {}), stop_reason=response.get('stopReason'))
            stop = response.get('stopReason')
            if stop == 'max_tokens':
                rec.update(status='TRUNCATED', error='The response hit the output limit and was truncated. It will not be exported as a valid result.')
            elif stop not in ('end_turn', 'stop_sequence'):
                rec.update(status='BLOCKED', error='The model response did not complete normally. Check the raw response.')
            else:
                parsed = parse_prediction(text, w, h, [label['name'] for label in config['labels']])
                if rec.get('candidate_mode') == 'exploratory':
                    parsed['hold'] = True
                rec.update(status='HELD' if parsed['hold'] else 'OK', hold=parsed['hold'], note=parsed['note'],
                           detections=restore_boxes(parsed, (rec['width'], rec['height']), (w, h)))
        except ValueError as exc:
            code = str(exc)
            rec.update(status=code if code in ('PARSE_ERROR', 'VALIDATION_ERROR') else 'VALIDATION_ERROR',
                       error=code if code in ('PARSE_ERROR', 'VALIDATION_ERROR') else 'The image or input settings exceed the supported limits.')
        except ReadTimeoutError:
            rec.update(status='UNKNOWN', error='The request timed out. Processing and billing status are unknown; no automatic retry was made.')
        except ClientError as exc:
            code = exc.response.get('Error', {}).get('Code', 'AWS_ERROR')
            rec.update(status='API_ERROR', error=f'{code}: Check the region, model ID, credentials, and permissions.')
        except BotoCoreError:
            rec.update(status='UNKNOWN' if attempted else 'API_ERROR', error='AWS authentication or connection error. If the call started, completion and billing status may be unknown.')
        except Exception as exc:
            logging.error('Run %s failed (%s)', rec['id'], type(exc).__name__)
            rec.update(status='UNKNOWN' if attempted else 'API_ERROR', error='Processing could not be completed. Check the server configuration. No automatic retry was made.')
        finally:
            rec['latency_s'] = round(time.monotonic() - started, 3)
            rec['finished_at'] = time.time()
            # Raw responses stay on this PC. Do not write image bytes or credentials into logs.
            self.save_run(rec)

    def connection_status(self, model):
        last = None
        if self.mode == 'bedrock':
            with self.connect() as db:
                for row in db.execute('SELECT payload FROM runs'):
                    run = json.loads(row['payload'])
                    if run.get('mode') != 'bedrock' or run.get('model_id') != model['invoke_id'] or run.get('region') != model['region'] or run.get('status') not in TERMINAL:
                        continue
                    if last is None or run.get('finished_at', run.get('created_at', 0)) > last.get('finished_at', last.get('created_at', 0)):
                        last = run
        return {
            'mode': self.mode,
            'model': {key: model[key] for key in ('key', 'display_name', 'invoke_id', 'region')},
            'auth_method': 'Access Key' if self.access_key else ('AWS Profile' if self.profile else 'Default credential chain'),
            'authentication': self.connection_checks.get(model['key'], {'status': 'unchecked', 'checked_at': None}),
            'last_inference': ({'status': last['status'], 'finished_at': last.get('finished_at', last.get('created_at')), 'error': last.get('error'), 'response_received': bool(last.get('stop_reason'))} if last else None),
        }

    def public_run(self, rec):
        return {k: v for k, v in rec.items() if k != 'raw_response'}

    def job(self, job_id):
        job = self.get('jobs', job_id)
        job['runs'] = [self.public_run(self.get('runs', key)) for key in job['run_ids']]
        for run in job['runs']:
            run['name'] = job.get('image_names', {}).get(run['image_id'], run['name'])
        job['complete'] = all(r['status'] in TERMINAL for r in job['runs'])
        return job


def create_app(settings=None):
    engine = Engine(settings)

    @asynccontextmanager
    async def lifespan(app):
        yield
        engine.pool.shutdown(wait=True)

    app = FastAPI(title='Bedrock Prelabel Studio', lifespan=lifespan)
    app.state.engine = engine

    @app.middleware('http')
    async def local_guard(request: Request, call_next):
        if request.url.hostname not in ('127.0.0.1', 'localhost', '[::1]', '::1', 'testserver'):
            return JSONResponse({'detail': 'This app is for local use only.'}, 403)
        origin = request.headers.get('origin')
        if origin and origin != str(request.base_url).rstrip('/'):
            return JSONResponse({'detail': 'Requests from other origins are not allowed.'}, 403)
        if request.headers.get('sec-fetch-site') == 'cross-site':
            return JSONResponse({'detail': 'Cross-site requests are not allowed.'}, 403)
        length = request.headers.get('content-length')
        if length and int(length) > engine.max_upload + 1024 * 1024:
            return JSONResponse({'detail': 'The upload exceeds the size limit.'}, 413)
        response = await call_next(request)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Cache-Control'] = 'no-store'
        response.headers['Content-Security-Policy'] = "default-src 'self'; img-src 'self' data: blob:; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'"
        return response

    @app.get('/api/health')
    def health():
        return {'mode': engine.mode, 'region': engine.region, 'classes': CLASSES, 'max_batch': engine.max_batch,
                'max_upload_mb': engine.max_upload // 1024 // 1024, 'max_references': engine.max_references, 'has_definitions': bool(engine.definitions.strip()),
                'aws_profile_configured': bool(engine.profile)}

    @app.get('/api/labels/default')
    def default_labels():
        return normalize_config()

    @app.post('/api/labels/parse')
    def parse_labels(req: XMLInput):
        try:
            return normalize_config(parse_config(req.xml))
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.post('/api/labels/normalize')
    def normalize_labels(req: LabelConfig):
        try:
            return normalize_config(req)
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.post('/api/prompt-preview')
    def prompt_preview(req: PromptPreviewInput):
        try:
            config = normalize_config(req.label_config)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        draft = not (req.image_ids and req.model_key)
        w, h = '[target image width]', '[target image height]'
        if not draft:
            image = engine.get('images', req.image_ids[0])
            model = engine.model(req.model_key)
            try:
                _, w, h = inference_image(engine.image_path(image['id']).read_bytes(), model['max_image_side'], model['max_image_bytes'])
            except ValueError as exc:
                raise HTTPException(400, str(exc))
        references = engine.references(req, config)
        return {'prompt': make_prompt(w, h, engine.definitions, config, req.instructions, references, req.candidate_mode), 'reference_count': len(references), 'draft': draft, 'width': None if draft else w, 'height': None if draft else h}

    @app.get('/api/models')
    def models():
        return {'models': engine.models}

    @app.get('/api/connection/status')
    def connection_status(model_key: str):
        return engine.connection_status(engine.model(model_key))

    @app.post('/api/connection')
    def connection(model_key: str | None = None):
        if engine.mode == 'demo':
            return {'ok': True, 'message': 'Demo mode. No connection to AWS was made.', **engine.connection_status(engine.models[0])}
        model = engine.model(model_key or (engine.models[0]['key'] if engine.models else ''))
        status = 'authenticated'
        message = 'AWS authentication verified. Check the inference history for actual model call results.'
        try:
            engine.session(model['region']).client('sts', verify=engine.ca_bundle, config=Config(connect_timeout=5, read_timeout=10, retries={'total_max_attempts': 1})).get_caller_identity()
        except ValueError as exc:
            status, message = 'error', str(exc)
        except (BotoCoreError, ClientError):
            status, message = 'error', 'AWS authentication failed. Check keys and tokens in .env, your profile login, and certificate settings.'
        engine.connection_checks[model['key']] = {'status': status, 'checked_at': time.time(), 'message': message}
        return {'ok': status == 'authenticated', 'message': message, **engine.connection_status(model)}

    @app.post('/api/images')
    async def images(file: UploadFile = File(...)):
        raw = await file.read(engine.max_upload + 1)
        await file.close()
        if len(raw) > engine.max_upload:
            raise HTTPException(413, 'The file exceeds the size limit.')
        try:
            return engine.store_image(raw, file.filename)
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.get('/api/images/{image_id}')
    def image(image_id: str):
        engine.get('images', image_id)
        return FileResponse(engine.image_path(image_id), media_type='image/png')

    @app.post('/api/jobs')
    def jobs(req: JobInput):
        return engine.submit(req)

    @app.get('/api/jobs/{job_id}')
    def job(job_id: str):
        return engine.job(job_id)

    @app.get('/api/runs/{run_id}/raw')
    def raw(run_id: str):
        rec = engine.get('runs', run_id)
        return {'mode': rec['mode'], 'status': rec['status'], 'raw_text': rec.get('raw_text', ''), 'stop_reason': rec.get('stop_reason'), 'usage': rec.get('usage')}

    @app.get('/api/jobs/{job_id}/export')
    def export(job_id: str, image_base_uri: str = ''):
        job = engine.job(job_id)
        if not job['complete']:
            raise HTTPException(409, 'Wait for the job to finish before exporting.')
        base = image_base_uri.strip().rstrip('/')
        if base:
            parsed = urlparse(base)
            if parsed.scheme not in ('s3', 'https') or not parsed.netloc or parsed.query or parsed.fragment or parsed.username or any(x in base for x in ['<', '>', '\\', '\n', '\r']):
                raise HTTPException(400, 'Enter a valid s3:// or https:// base URI for the images. Presigned URLs are not supported.')
        tasks = []
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
            for rec in job['runs']:
                if rec['status'] not in GOOD:
                    continue
                filename = rec['image_id'] + '.png'
                uri = base + '/' + filename if base else 'images/' + filename
                tasks.append(labelstudio_task(rec, uri))
                archive.write(engine.image_path(rec['image_id']), 'images/' + filename)
            archive.writestr('tasks.json' if base else 'tasks.template.json', json.dumps(tasks, ensure_ascii=False, indent=2))
            configs = {r.get('label_config_sha256', 'legacy'): r.get('label_config') for r in job['runs'] if r.get('label_config')}
            for key, cfg in configs.items():
                filename = 'label-config.xml' if len(configs) == 1 else 'label-config-' + key[:12] + '.xml'
                archive.writestr(filename, cfg['xml'])
            archive.writestr('report.json', json.dumps(job, ensure_ascii=False, indent=2))
            archive.writestr('README.txt', 'Mode: ' + engine.mode + '\n' +
                ('Place the images at the specified base URI, then import tasks.json. This app has not uploaded them.\n' if base else 'tasks.template.json uses relative paths. Place images/ in storage accessible to Label Studio, update the image URIs in data, then import the tasks.\n') +
                'Use the canonical PNG images so box coordinates match. Match the Image / RectangleLabels names in label-config.xml to the prediction JSON. Predictions are unreviewed suggestions. DEMO is not real inference.\n')
        return Response(buffer.getvalue(), media_type='application/zip', headers={'Content-Disposition': f'attachment; filename="prelabel-{engine.mode}-{job_id[:8]}.zip"'})

    app.mount('/static', StaticFiles(directory=ROOT / 'app' / 'static'), name='static')

    @app.get('/')
    def index():
        return FileResponse(ROOT / 'app' / 'static' / 'index.html')

    return app
