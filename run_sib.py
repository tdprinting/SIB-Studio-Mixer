"""Entry script used by PyInstaller and for running from source: python run_sib.py"""
import sys

if len(sys.argv) > 1 and sys.argv[1] == "cli":
    from sib_studio.core.cli import main
    main(sys.argv[2:])
else:
    try:
        from sib_studio.app import main
        main()
    except Exception:
        # Windowed PyInstaller builds have no console for CI startup errors.
        import os
        if os.environ.get("SIB_SMOKE_TEST") and (ini := os.environ.get("SIB_SETTINGS_INI")):
            from pathlib import Path
            import traceback
            Path(ini).with_suffix(".error.log").write_text(traceback.format_exc(), encoding="utf-8")
        raise
