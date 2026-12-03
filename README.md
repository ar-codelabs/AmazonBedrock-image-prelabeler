# Prelabel Studio

A local web application that calls Amazon Bedrock to propose bounding boxes for images. The interface and model explanations use English.

**Prototype only.** This app does not train a task-specific model. Few-shot images provide context; they do not update model weights. Predictions may miss defects or include normal regions. This is not for production use and is not an official AWS guide.

**Labels & Prompt 01 → Save → Image Analysis 02 → Preview request → Generate Prelabels → Review**

## Demo video

[![Watch the Prelabel Studio demo on YouTube](https://img.youtube.com/vi/UxSddCxZFfk/hqdefault.jpg)](https://youtu.be/UxSddCxZFfk)

**[Watch the demo on YouTube](https://youtu.be/UxSddCxZFfk)** — Click the thumbnail or link to open the video on YouTube.

## 1. Requirements and quick start

- Python 3.11 or later. On Windows, also install the Python launcher (`py`).
- Internet access to install dependencies and reach AWS.
- An AWS identity permitted to invoke your selected image-capable Bedrock model through Converse.
- Label definitions or labeled reference images for live inference.

Python serves both the API and web interface. Node.js and a frontend build are not required. The default mode is **live Bedrock inference**, which can incur charges. Use `APP_MODE=demo` for fixed test boxes without AWS calls.

### macOS / Linux

```bash
cd bedrock-prelabel-web
cp .env.example .env
# Complete the configuration in sections 2–5 before starting.
bash start.sh
```

### Windows

1. Extract the project ZIP.
2. Copy `.env.example` to `.env` in the project folder. Ensure the file is not named `.env.txt`.
3. Fill in the settings below.
4. Run `start.bat`.

Open `http://127.0.0.1:8000`. If you changed `APP_PORT`, use that port instead. Stop the server with `Ctrl+C`. Restart it after any `.env` change.

The startup scripts create `.venv`, install dependencies, and create `.env` only if it does not already exist. They do not overwrite an existing `.env`.

### Manual startup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
# Copy .env.example to .env only if you have not already configured it.
python run.py
```

On Windows, activate with `.venv\Scripts\activate`. The launcher uses the operating system trust store without disabling TLS verification.

## 2. Find each .env value

The walkthrough uses **US East (N. Virginia), `us-east-1`**. This is also the default in `.env.example` and the application code.

| Variable | Where the value comes from |
|---|---|
| `AWS_REGION` | AWS console Region selector. For this walkthrough, select US East (N. Virginia) and enter `us-east-1`. |
| `AWS_PROFILE` | A name configured on your own PC, such as `customer-bedrock`. It is **not** a value copied from the Bedrock console. |
| `AWS_ACCESS_KEY_ID` | Temporary credentials from your AWS access portal, or an IAM access key approved by your administrator. |
| `AWS_SECRET_ACCESS_KEY` | The secret paired with that access key. |
| `AWS_SESSION_TOKEN` | Required for temporary credentials; copy it with the matching key pair. Leave empty for long-term IAM user keys. |
| `BEDROCK_MODEL_ID` | The model ID or supported inference profile ID/ARN for the model you will invoke. See section 4. |
| `BEDROCK_MODEL_NAME` | A display name you choose for the dropdown. It does not grant access or select a different model. |
| `MODEL_CONFIG_PATH` | Optional local JSON file for multiple models. Leave empty for the single-model setup. |
| `APP_MODE` | Set locally: `bedrock` for live calls or `demo` for fixed test results. |
| `APP_PORT` | A local port you choose, normally `8000`. |
| `AWS_CA_BUNDLE` | Optional local certificate bundle path supplied by your organization, not a Bedrock console value. |
| `CLASS_DEFINITIONS` | Your approved label criteria. You can instead enter criteria and examples in the UI. |

### Select the Region

1. Sign in to the AWS console using your organization's approved account and role.
2. Open **Amazon Bedrock**.
3. Use the console Region selector to choose **US East (N. Virginia)**.
4. Set `AWS_REGION=us-east-1` in `.env`.
5. Select a model available from that Region and obtain its invocation ID as described below.

The Region in `.env` overrides the shell environment and the AWS profile's default Region for this app. If `MODEL_CONFIG_PATH` is set, each enabled model's `region` controls its inference client instead. Authentication checks use the main `AWS_REGION`.

If the UI shows an unexpected Region, check `.env`, then the optional models JSON, and restart the server. A `us.` inference profile prefix is not a specific Region such as `us-east-1`. Cross-Region profiles may route requests to other supported Regions; verify your organization's routing requirements.

## 3. Configure AWS authentication

Choose **one** method. Signing in to the AWS console does not automatically authenticate this local Python application.

### Option A: SSO profile on your PC

1. Install AWS CLI v2.
2. Ask your administrator for the AWS access portal start URL (or issuer URL), SSO Region, account, and permitted role. Administrators can find the portal information in **IAM Identity Center → Settings**.
3. In a terminal, run:

   ```bash
   aws configure sso --profile customer-bedrock
   ```

4. Follow the prompts and browser sign-in. Select the approved account and role. Use `us-east-1` as the default client Region. The **SSO Region can be different**; use the one your organization provides.
5. Sign in and check your identity:

   ```bash
   aws sso login --profile customer-bedrock
   aws sts get-caller-identity --profile customer-bedrock
   ```

6. Set `.env` as follows, leaving all three explicit credential fields empty:

   ```dotenv
   AWS_PROFILE=customer-bedrock
   AWS_ACCESS_KEY_ID=
   AWS_SECRET_ACCESS_KEY=
   AWS_SESSION_TOKEN=
   ```

Use `aws configure list-profiles` to find existing local profile names. If the SSO session expires, sign in again.

### Option B: Temporary credentials from the AWS access portal

1. Open your organization's **AWS access portal** and sign in.
2. Select the AWS account and role you are authorized to use.
3. Open **Access keys** for that role to view command-line credentials.
4. Copy the access key ID, secret access key, and session token from the same credential set.
5. Paste only the values into `.env`, without shell `export` commands:

   ```dotenv
   AWS_PROFILE=
   AWS_ACCESS_KEY_ID=<temporary-access-key-id>
   AWS_SECRET_ACCESS_KEY=<matching-secret-access-key>
   AWS_SESSION_TOKEN=<matching-session-token>
   ```

6. When the credentials expire, obtain a fresh set, replace **all three values**, and restart the app.

### Option C: IAM user keys, if approved by your organization

1. Open **IAM → Users → your authorized IAM user → Security credentials**.
2. In **Access keys**, select **Create access key** if you are authorized to do so.
3. Follow the use-case and confirmation steps shown in the console.
4. Copy the access key ID and secret access key when shown. An existing secret access key cannot be retrieved later.
5. Set the key pair in `.env`, leaving `AWS_PROFILE` and `AWS_SESSION_TOKEN` empty.

An access key does not add permissions to the user. Have your administrator grant the required model invocation access. Do not use root account access keys.

Explicit access keys take precedence over `AWS_PROFILE`. Do not leave an old key pair populated when switching to SSO. Never commit `.env` or share credentials in screenshots, prompts, or reports.

## 4. Find BEDROCK_MODEL_ID in the console

### Model catalog

1. In **Amazon Bedrock**, confirm the Region is **US East (N. Virginia)**.
2. Open **Model catalog** and select a model that supports **image input** and the **Converse API**.
3. Open its details or API request example and locate the **Model ID** / `modelId` value.
4. If direct on-demand invocation is supported for your use case, copy that value into `BEDROCK_MODEL_ID`.
5. Enter a readable dropdown label in `BEDROCK_MODEL_NAME`.

### If an inference profile is required

1. Open the console's **Cross-Region inference / Inference profiles** view, where available, or the model's playground inference selection.
2. Select the approved profile for the model and source Region.
3. Copy the **inference profile ID or ARN** into `BEDROCK_MODEL_ID` instead of the foundation model ID.
4. Confirm the profile's destination Regions and permissions with your administrator.

Console navigation can vary. The CLI alternatives below retrieve the exact IDs without running inference. A listed model or active profile does not by itself prove that your identity can invoke it.

```bash
aws bedrock list-foundation-models --region us-east-1 --profile customer-bedrock --query "modelSummaries[?contains(inputModalities, 'IMAGE') && contains(outputModalities, 'TEXT')].[modelName,modelId]" --output table

aws bedrock list-inference-profiles --region us-east-1 --profile customer-bedrock --query "inferenceProfileSummaries[].[inferenceProfileName,inferenceProfileId,status]" --output table

aws bedrock get-inference-profile --region us-east-1 --profile customer-bedrock --inference-profile-identifier <your-profile-id>
```

These terminal commands use your local AWS CLI configuration; they do **not** automatically read this application's `.env`. For the key-based setup, use the corresponding console steps or configure a separate approved CLI credential source.

Use the exact ID, not the display name. Your identity needs the relevant `bedrock:InvokeModel` permissions, including profile/model resources and destination Region access where applicable. Complete any provider access requirements shown for the model. Do not assume that all models accept images or support the same invocation mode.

## 5. Complete .env and verify the connection

Example using a local SSO profile:

```dotenv
APP_MODE=bedrock
AWS_REGION=us-east-1
AWS_PROFILE=customer-bedrock
AWS_ACCESS_KEY_ID=
AWS_SECRET_ACCESS_KEY=
AWS_SESSION_TOKEN=
BEDROCK_MODEL_ID=<exact-model-or-inference-profile-id>
BEDROCK_MODEL_NAME=My approved vision model
MODEL_CONFIG_PATH=
APP_PORT=8000
```

1. Replace the placeholder with an actual invocation ID. Do not include the angle brackets.
2. Save `.env` and restart the server.
3. Open **Image Analysis 02** and verify the selected model and Region.
4. Click **Check connection**. This checks AWS authentication through STS; it does not run inference or prove model invocation access.
5. Return to **Labels & Prompt 01** and enter inspection criteria or prepare reference images.
6. Save, return to step 02, and test one target image using the workflow below. **Generate Prelabels** makes a paid request after confirmation.

The connection panel shows authentication status and the last recorded inference for the selected model and Region. Past success is historical evidence, not a guarantee of current permissions.

### Optional app settings

| Variable | Default | Purpose |
|---|---|---|
| `DATA_DIR` | `data` | Local images, job records, and results. |
| `MAX_BATCH_IMAGES` | `10` | Maximum targets per batch; processed sequentially. |
| `MAX_REFERENCE_IMAGES` | `5` | Maximum examples per target; application cap is 19. |
| `MAX_UPLOAD_MB` | `10` | Per-file upload limit. |
| `MAX_IMAGE_PIXELS` | `20000000` | Maximum decoded image pixel count. |
| `MAX_IMAGE_SIDE` | `4096` | Maximum inference image side length. |
| `MAX_MODEL_IMAGE_BYTES` | `3000000` | Application limit for encoded image bytes. |
| `MAX_OUTPUT_TOKENS` | `4096` | Requested output token cap. |

These are application settings, not universal Bedrock service limits. Check the selected model's limits. Resizing can obscure small defects.

### Multiple models

Copy `config/models.example.json` to `config/models.json`, enter real invocation IDs, Regions, and display names, then set:

```dotenv
MODEL_CONFIG_PATH=config/models.json
```

This file takes precedence over the single-model fields. Only enabled models appear in the UI. Check each model's `region`; changing `AWS_REGION` alone does not change these per-model Regions. `config/models.json` is excluded from the distribution ZIP and Git.

## 6. Use the web interface

Follow the tabs in order: **Labels & Prompt 01 → Image Analysis 02 → Preview → Generate → Review**. Start with one target image for your first walkthrough.

The screenshots below show the interface before uploading images. Model selection and connection history are examples from the capture environment; your app displays the values configured for your AWS account.

### Labels & Prompt 01

![Labels & Prompt 01: label definitions, shared instructions, and save controls](docs/images/01-labels-and-prompt.png)

1. Click a colored label to edit its name, color, and description. The initial 14 FAOI codes are provided without invented definitions.
2. Describe visual features, similar patterns, exclusions, and intended box boundaries.
3. Enter shared criteria under **Additional instructions · Applies to all labels**.
4. Optionally import your **Label Studio XML**. One RectangleLabels control linked to an Image is supported. Matching descriptions and human review fields are preserved.
5. Click **Save Labels & Prompt**, then **Continue to Image Analysis 02**.

Label drafts are kept in browser localStorage. The additional-instructions field starts empty on reopening the page and displays example placeholder text; re-enter your instructions and save to confirm the settings. Unsaved edits block request preview and generation. Existing results retain their original settings.

The gray example text is a **placeholder**, not an instruction sent to Bedrock. Replace it with your own inspection context, domain guidance, and criteria for proposing boxes. Save before proceeding to step 02 so the preview uses your confirmed settings.

### Image Analysis 02

![Image Analysis 02: model connection, target upload, few-shot references, prompt preview, and prediction review](docs/images/02-image-analysis.png)

The screenshot expands the setup panel to show all controls. In the running app, scroll inside that panel to reach the preview and generation buttons. The prediction area remains empty until you generate results.

The target-image picker requests **Downloads** as its starting folder; the few-shot reference **Choose Files** picker requests **Desktop**. Supporting browsers may remember your last selection separately for each picker. Browsers without the preferred-folder API use their standard file picker, whose starting folder is controlled by the browser/OS. You can always navigate to another folder or drag target images into the drop zone.

1. Select the model and check the connection status.
2. Upload JPEG or PNG target images.
3. Add one or more few-shot references. Use examples with class labels and reference boxes; optionally enter a matching label and explanation for each image.
4. Choose a prediction mode:
   - **Exploratory:** requests 1–5 tentative suggestions, including weak evidence. All results are held for human review. Normal regions may be included.
   - **Conservative:** requests evidence-supported suggestions and allows an empty result.
5. Click **Preview images & final prompt**. Check the target, all references, and the exact prompt. Previewing does not invoke Bedrock.
6. Click **Generate Prelabels** and accept the paid-request confirmation.
7. Review boxes, model confidence, notes, and the raw response.

For the first run, confirm that the preview contains your saved label descriptions and shared instructions, the correct target image, and every intended reference. After generation, compare each proposed class and box with the image. The displayed confidence is the LLM's self-reported confidence, not validated accuracy; use it only as a reference for human review.

Each request includes **all reference image bytes + reference descriptions + one target image**. A batch repeats the references with every target. Reference count and size affect usage. Requests exceeding the application payload limit are rejected before inference.

Changing labels, instructions, references, targets, model, or prediction mode invalidates the preview. Save label changes and preview again. An image-free draft preview is available but cannot enable generation.

Confidence percentages are model self-estimates, not measured accuracy or calibrated probabilities. Missing confidence is displayed as not provided. No predictions does not establish that an image is normal. Failed responses never become fabricated fallback boxes.

### Where to edit the Full final prompt

**Full final prompt** is a read-only preview assembled from the settings below. Edit the source settings, then click **Preview images & final prompt** again; typing into the preview itself is not supported.

| Content in the final prompt | Where to edit it |
|---|---|
| `Allowed classes` and `labels[].name` | **Labels & Prompt 01** → open a colored label card → edit its name, or use **Add label**. |
| `labels[].description` | In the same label card, enter visual features, exclusions, and intended box boundaries. |
| `reviewer_instructions` | **Labels & Prompt 01** → **Additional instructions · Applies to all labels**. Placeholder text is not sent. |
| `reference_images[].label` and `.description` | **Image Analysis 02** → add few-shot references → edit each reference's label and explanation. A supplied reference label must match the current label list. |
| Conservative or exploratory candidate rules | **Image Analysis 02** → **Prediction mode**. |
| `global_class_definitions` | Optional server-wide `CLASS_DEFINITIONS` in `.env`. Restart the server after editing. Leave this empty if you provide definitions through the UI. |
| `TARGET image dimensions` | Calculated automatically from the target after image preprocessing. Upload the intended target; do not type dimensions into the prompt. |
| Opening role/domain statement, JSON response schema, coordinate rules, confidence explanation, and English response requirement | Developer customization: edit `PROMPT` in [app/domain.py](app/domain.py). |
| Prompt assembly, exploratory-mode overrides, and the closing instruction | Developer customization: edit `make_prompt()` in [app/domain.py](app/domain.py). |
| Text sent before each reference image (`REFERENCE n: analyze this example image…`) and the target marker (`TARGET image:`) | Developer customization: edit `Engine.invoke()` in [app/main.py](app/main.py). These image-context text blocks are sent separately from the text displayed under **Full final prompt**. |

This table covers all instruction text currently sent by the app to Bedrock. The request uses one user message containing the reference markers/images, target marker/image, and assembled prompt; there is no separate system prompt or implemented RAG/Knowledge Base prompt. The example placeholder in the UI is in [app/static/index.html](app/static/index.html) and is not sent unless you enter that text yourself. Preview headings such as `[Draft …]` and `[Target …]` are display-only text in [app/static/app.js](app/static/app.js), not model instructions.

**Typical workflow:** edit label definitions and shared instructions in step 01 → click **Save Labels & Prompt** → continue to step 02 → update references or prediction mode → click **Preview images & final prompt** → expand **Full final prompt** and verify the text → click **Generate Prelabels**.

For example, put a label-specific definition such as “Thin, irregular dark lines; exclude regular grid lines” in that label's **description**. Put a shared rule such as “Propose suspicious regions for human review; do not make a final defect decision” in **Additional instructions**.

The image files themselves are sent as separate image content, not encoded into the displayed prompt text. The preview shows these images above the text. Each target has its own prompt and dimensions; all selected references accompany each target. The selected model and Region are request settings, not editable text inside the prompt.

For code changes, review both `PROMPT` and `make_prompt()`: exploratory overrides currently replace exact phrases from the base template, so changing those phrases also requires updating the matching overrides. Update `PROMPT_VERSION` when changing prompt behavior, restart the server, and preview again. If changing the response schema or coordinate convention, update the response validation and relevant tests as well. The image/text request assembly is in `Engine.invoke()` in [app/main.py](app/main.py).

### Reset and refresh

**Reset workspace** clears selected images, references, and displayed results while keeping label/prompt settings and local records. Refreshing starts with an empty result view. Reset does not delete cached records or cancel a server-side job already running.

### English and user content

The interface, validation messages, and new model explanations use English. User-entered label names, descriptions, prompts, filenames, and historical records remain unchanged. New requests use an English prompt version so older Korean results are not reused under the new signature.

## 7. Troubleshooting

| Symptom | What to check |
|---|---|
| UI shows the wrong Region | `.env` `AWS_REGION`, optional model JSON `region`, then server restart. |
| Authentication fails | Expired SSO session or temporary credentials, incomplete key pair, stale explicit keys overriding a profile, certificate configuration. |
| Authentication succeeds but inference fails | Model ID, Region support, model/provider access, invocation permissions, and profile destination Regions. |
| On-demand invocation is unsupported | Use the appropriate supported inference profile ID/ARN. |
| Generate button is disabled | Save step 01, choose a model and target, then preview the exact current request. |
| Preview is invalid after editing | Save label/prompt changes and preview again in step 02. |
| No predicted boxes | Read the model note and refine label criteria and examples; this is not a normality verdict. |
| `TRUNCATED` | The response reached the output limit. Review the raw response and supported output settings. |
| `UNKNOWN` after timeout | Completion and billing status are unknown. The app does not automatically retry. |
| Port already in use | Set another `APP_PORT`, restart, and use the new port in the browser. |

## 8. Behavior and limits

- Local, single-user application bound to loopback; not a shared or public service.
- One inference at a time, with no automatic AWS inference retry.
- EXIF-aware image normalization, canonical PNG storage, coordinate restoration after resizing, and strict class/box/JSON validation.
- Exact input/settings signatures reuse existing results, including failures. There is no force-rerun feature.
- Pending records left after a forced shutdown are marked `UNKNOWN` on restart.
- Local records and images remain in `DATA_DIR`. They may contain customer information; exclude them from distribution.
- No direct box editing, team management, automatic S3 publishing, or Label Studio API import in the web UI.
- Compatibility export APIs remain available, but the web UI does not expose result ZIP export. Label Studio XML download is still available.
- `REVIEWED`, `HELD`, and review notes are human review fields; the model does not submit annotations on behalf of a reviewer.

## 9. Future architecture · Not implemented

![Proposed flow from review through model training, evaluation, approved inference, and S3 storage](app/static/aws-agent-architecture.svg)

**Review → Task-specific model training and evaluation → Approved model inference → S3 storage.** Cloud automation and model training/deployment in this diagram are not implemented in the current app.

<details>
<summary>Proposed components and responsibilities</summary>

1. The web backend stores input images in S3 and passes a job ID and S3 location to a Bedrock Agent.
2. Action Group Lambda tools retrieve images, label criteria, and references, then call the analysis model.
3. Tools validate the response, store results in S3 output, and return job status and S3 references to the Agent.
4. Predictions are converted to Label Studio tasks for human review. A separate approval API writes approved training labels to S3 reviewed.
5. Labels are converted to the training format and split into training, validation, and independent evaluation sets. Train with SageMaker AI or Rekognition Custom Labels and evaluate detection quality and false positives on normal samples.
6. Deploy only an approved model. Predictions return to human review and S3 storage.

The Agent coordinates tool calls; the training service trains the model. Training tools start a job and return its ID, with separate status queries. SageMaker AI and Rekognition Custom Labels are alternatives, not interchangeable deployments of the same model. Plan permissions, idempotency, budgets, and failure handling before implementation.

</details>

## 10. Tests and distribution

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

Automated tests use demo or mocked responses, not paid Bedrock inference. They cover image handling, validation, prompt construction, caching, exports, and job recovery. English UI checks also cover save/preview gating, reset, errors, keyboard navigation, and mobile layouts. Windows scripts are provided; native Windows execution requires separate verification.

Distribute source files and configuration examples only. `.gitignore` excludes `.env`, `config/models.json`, `.venv`, caches, and runtime `data/`. Before pushing a new repository, inspect `git status --short` and `git diff --cached` for secrets or customer files under other names. Each recipient creates their own `.env`.

## Official references

- AWS CLI SSO configuration: https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-sso.html
- AWS access portal credentials: https://docs.aws.amazon.com/singlesignon/latest/userguide/howtogetcredentials.html
- IAM access keys: https://docs.aws.amazon.com/IAM/latest/UserGuide/id_credentials_access-keys.html
- Bedrock model information: https://docs.aws.amazon.com/bedrock/latest/userguide/models-get-info.html
- Bedrock inference profiles: https://docs.aws.amazon.com/bedrock/latest/userguide/inference-profiles-use.html
- Bedrock Converse API: https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_Converse.html
- Label Studio prediction format: https://labelstud.io/guide/predictions.html

## Security scan review

See [the scan review](docs/security-scan-review.md) for the supplied 22 findings, code changes, false-positive analysis, and verification scope. Rescan the updated distribution with the original service before treating those findings as closed.

### Build a clean source ZIP

```bash
python scripts/build_distribution.py --output ../outputs/bedrock-prelabel-web-security-fixed.zip
```

This command uses an explicit source-file allowlist. Do not compress the entire working folder with old ZIPs inside it: scanners may also inspect those obsolete nested archives. Add newly required source files to the builder allowlist before distributing.
