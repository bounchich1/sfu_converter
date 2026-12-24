"""Include the canonical plugin in wheels without maintaining a second source copy."""

from pathlib import Path
from shutil import copyfile

from setuptools import setup
from setuptools.command.build_py import build_py


class BuildPy(build_py):
    def run(self):
        super().run()
        source = Path(__file__).parent / "plugins/sfu-converter"
        for file in source.rglob("*"):
            if (
                file.is_file()
                and not file.is_symlink()
                and "__pycache__" not in file.parts
                and file.suffix in {".md", ".json", ".yaml", ".py", ".docx"}
            ):
                target = Path(self.build_lib) / "sfu_converter/plugin_bundle" / file.relative_to(source)
                target.parent.mkdir(parents=True, exist_ok=True)
                copyfile(file, target)


setup(cmdclass={"build_py": BuildPy})
