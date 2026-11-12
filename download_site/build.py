"""Build the download page and guided installer from the verified desktop ZIP."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / 'build'
PUBLIC = BUILD / 'public'

def digest(path):
    return hashlib.file_digest(path.open('rb'), 'sha256').hexdigest()

def main():
    release = json.loads((ROOT / 'release.json').read_text(encoding='utf-8'))
    archive = (ROOT / release['windows']['archive']).resolve()
    if digest(archive) != release['windows']['sha256']:
        raise ValueError('Desktop archive checksum mismatch')
    if not PUBLIC.resolve().is_relative_to(ROOT):
        raise ValueError('Output escaped workspace')
    if PUBLIC.exists():
        shutil.rmtree(PUBLIC)
    payload = BUILD / 'payload'
    if payload.exists():
        shutil.rmtree(payload)
    with zipfile.ZipFile(archive) as bundle:
        for member in bundle.infolist():
            target = (payload / member.filename).resolve()
            if not target.is_relative_to(payload.resolve()):
                raise ValueError('Unsafe archive entry')
        bundle.extractall(payload)
    if not (payload / 'paper_agent.exe').is_file():
        raise ValueError('Missing application executable')
    stem = f"Daylex-Setup-{release['version']}-b{release['build']}-windows-x64-r{release['installerRevision']}"
    major, minor, build = release['minimumVcRuntime']
    (BUILD / 'release.iss').write_text(
        f'#define ReleaseVersion "{release["version"]}"\n'
        f'#define ReleaseBuild "{release["build"]}"\n'
        f'#define SetupFilename "{stem}"\n'
        f'#define RuntimeMajor {major}\n#define RuntimeMinor {minor}\n#define RuntimeBuild {build}\n', encoding='utf-8')
    compiler = ROOT / 'tools/inno/ISCC.exe'
    subprocess.run([str(compiler), str(ROOT / 'setup.iss')], check=True)
    setup = PUBLIC / 'downloads' / f'{stem}.exe'
    metadata = dict(version=release['version'], build=release['build'], installerRevision=release['installerRevision'], channel=release['channel'],
                    windows=dict(url=f'downloads/{setup.name}', bytes=setup.stat().st_size,
                                 sha256=digest(setup), authenticode=False), macos=None)
    (PUBLIC / 'release.json').write_text(json.dumps(metadata, indent=2)+'\n', encoding='utf-8')
    (PUBLIC / 'downloads' / f'{setup.name}.sha256').write_text(f'{digest(setup)}  {setup.name}\n')
    substitutions = {'VERSION': release['version'], 'BUILD': str(release['build']),
                     'SIZE': f'{setup.stat().st_size / 1000000:.1f}'.replace('.', ','),
                     'DOWNLOAD': metadata['windows']['url'], 'SHA256': digest(setup)}
    html = (ROOT / 'index.template.html').read_text(encoding='utf-8')
    for key, value in substitutions.items():
        html = html.replace('{{'+key+'}}', value)
    if '{{' in html:
        raise ValueError('Unexpanded template token')
    (PUBLIC / 'index.html').write_text(html, encoding='utf-8')
    for name in ['style.css', 'app.js', 'favicon.svg']:
        shutil.copy2(ROOT / name, PUBLIC / name)
    fonts = PUBLIC / 'fonts'
    fonts.mkdir(exist_ok=True)
    for name in ['Inter-Regular.ttf', 'Inter-SemiBold.ttf', 'OFL.txt']:
        shutil.copy2(ROOT.parent / 'paper_agent/assets/fonts' / name, fonts / name)
    print(json.dumps(metadata, indent=2))

if __name__ == '__main__':
    main()
