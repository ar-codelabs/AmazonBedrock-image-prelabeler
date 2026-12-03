"""Build a source-only release using an explicit allowlist, never nested archives."""
import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent.parent
FILES = (
    '.env.example', '.gitignore', '.github/workflows/tests.yml',
    'README.md', 'requirements.txt', 'requirements-dev.txt',
    'run.py', 'start.sh', 'start.bat',
    'app/__init__.py', 'app/main.py', 'app/domain.py', 'app/label_config.py',
    'app/static/index.html', 'app/static/app.js', 'app/static/style.css',
    'app/static/aws-agent-architecture.svg',
    'config/label-studio.default.xml', 'config/models.example.json',
    'tests/test_app.py', 'docs/security-scan-review.md',
    'docs/images/01-labels-and-prompt.png',
    'docs/images/02-image-analysis.png',
    'scripts/build_distribution.py',
)


def build(destination):
    destination = Path(destination).resolve()
    sources = [ROOT / name for name in FILES]
    if destination in sources:
        raise ValueError('Output must not overwrite a source file.')
    for source in sources:
        if not source.is_file() or source.is_symlink():
            raise ValueError(f'Missing or symlinked source: {source.relative_to(ROOT)}')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(destination, 'w', ZIP_DEFLATED) as archive:
        for name in FILES:
            archive.write(ROOT / name, Path(ROOT.name) / name)
    with ZipFile(destination) as archive:
        expected = {f'{ROOT.name}/{name}' for name in FILES}
        if set(archive.namelist()) != expected or archive.testzip() is not None:
            raise ValueError('Distribution validation failed.')
        if any(name.lower().endswith(('.zip', '.tar', '.gz', '.7z', '.rar')) for name in archive.namelist()):
            raise ValueError('Nested archive detected.')
    print(f'Built and verified {len(FILES)} source files: {destination}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    build(parser.parse_args().output)
