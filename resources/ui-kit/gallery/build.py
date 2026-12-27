"""Builds a place that shows every block of the kit. python build.py <icon folder> <out.rbxl>
The pictures are baked in as pixels, so nothing has to be uploaded to look at them. Games never ship this."""
import base64, json, subprocess, sys, tempfile
from pathlib import Path
from PIL import Image

HERE = Path(__file__).resolve().parent
KIT = HERE.parent

def main(icons, out):
    pictures = {p.stem: p for p in [*sorted((KIT/"art").glob("*.png")), *sorted(Path(icons).glob("*.png"))]}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"pixels").mkdir()
        for name, path in pictures.items():
            im = Image.open(path).convert("RGBA")
            most = 256 if name in ("rays", "logo") else 56 if name == "studs" else 112
            im.thumbnail((most, most), Image.LANCZOS)
            data = base64.b64encode(im.tobytes()).decode()
            parts = [data[i:i+150000] for i in range(0, len(data), 150000)]
            (root/"pixels"/(name+".model.json")).write_text(json.dumps(dict(className="Folder", children=[
                dict(name="P%02d" % i, className="StringValue", properties=dict(Value=v)) for i, v in enumerate(parts)],
                attributes=dict(W=im.width, H=im.height))))
        project = dict(name="UiGallery", tree={"$className": "DataModel",
            "Lighting": {"$className": "Lighting", "$properties": {"Technology": "ShadowMap"}},
            "Workspace": {"$className": "Workspace"},
            "ReplicatedStorage": {"$className": "ReplicatedStorage", "Pixels": {"$path": (root/"pixels").as_posix()}},
            "StarterPlayer": {"$className": "StarterPlayer", "StarterPlayerScripts": {"$className": "StarterPlayerScripts",
                "Kit": {"$path": (KIT/"src/client").as_posix()},
                "Gallery": {"$path": (HERE/"src/Gallery.client.luau").as_posix()}}}})
        (root/"default.project.json").write_text(json.dumps(project))
        subprocess.run([str(KIT.parent/"tools/rojo.exe"), "build", str(root/"default.project.json"), "-o", str(out)], check=True)

if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]).resolve())
