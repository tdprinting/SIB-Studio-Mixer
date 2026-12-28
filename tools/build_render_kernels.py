"""Build SIB's optional offline mix accelerator for the current platform and CPU."""
from pathlib import Path
import platform
import subprocess
import sys
import os
import shutil

root = Path(__file__).resolve().parents[1]
src = root / "native" / "render_kernels.cpp"
work = root / "build" / "kernels"
work.mkdir(parents=True, exist_ok=True)
arch = platform.machine().lower()
suffix = {"win32": "dll", "darwin": "dylib"}.get(sys.platform, "so")
name = f"mix_{sys.platform}_{arch}.{suffix}"
if sys.platform == "win32":
    if arch != "amd64":
        raise SystemExit("Windows accelerator requires an x64 build.")
    vswhere = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
    home = subprocess.check_output([str(vswhere), "-latest", "-products", "*", "-requires",
                                    "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property",
                                    "installationPath"], text=True).strip()
    env = Path(home) / "VC/Auxiliary/Build/vcvars64.bat"
    if not env.exists():
        raise SystemExit("Install Visual C++ x64 tools to rebuild the optional accelerator.")
    # Keep compiler inputs in the private build directory.
    shutil.copyfile(src, work / src.name)
    (work / "compile.bat").write_text(
        f'@echo off\ncall "{env}" >nul || exit /b 1\n'
        f'cl /nologo /O2 /fp:precise /MT /LD /std:c++17 /EHsc {src.name} /link /OUT:{name}\n',
        encoding="utf-8")
    subprocess.run(["cmd.exe","/d","/c","compile.bat"], cwd=work, check=True)
else:
    subprocess.run(["c++", "-std=c++17", "-O3", "-ffp-contract=off", "-fPIC",
                    "-dynamiclib" if sys.platform=="darwin" else "-shared",
                    str(src), "-o", name], cwd=work, check=True)
shutil.copyfile(work / name, root / "sib_studio" / "data" / name)
print("Built", name)
