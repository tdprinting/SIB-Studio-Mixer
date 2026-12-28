"""Package the desktop mix and session metadata for iPhone playback."""
import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sib_studio.core.project import Project
from sib_studio.core.audio_io import save_audio


def package(path, output):
    """Use only with a trusted desktop project. Render all active FX on this computer."""
    project = Project.open(str(path))
    missing = [f["path"] for f in project.pool.files.values()
               if not (path.parent/f["path"]).is_file()]
    if missing:
        raise FileNotFoundError(f"Relink missing media in Studio first: {missing[0]}")
    with TemporaryDirectory() as temp:
        mix = Path(temp)/"SIB preview.wav"
        save_audio(str(mix),project.mixdown(),project.sr)
        with ZipFile(output,"x",ZIP_DEFLATED,compresslevel=2) as bundle:
            bundle.write(path,path.name)
            bundle.write(mix,mix.name)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project",type=Path)
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    out=args.output or args.project.with_suffix(".preview.zip")
    package(args.project,out)
    print(out)
