#!/bin/sh
# HA OS • Advanced SSH & Web Terminal • home-assistant/core #199235
set -eu
mode=${1:---check}
case "$mode" in
  --check|--apply|--restore) ;;
  *) echo 'Használat: sh midea-fix.sh [--check|--apply|--restore]' >&2; exit 2 ;;
esac
docker exec -i homeassistant python3 -I - "$mode" <<'PY'
import ast, json, os, sys, tempfile, hashlib, fcntl
from pathlib import Path
from importlib.metadata import version

root = Path("/usr/src/homeassistant/homeassistant/components/midea")
config = Path("/config")
mode = sys.argv[1]
core = version("homeassistant")
print("Home Assistant Core", core, flush=True)
def require(ok, msg):
    if not ok:
        sys.exit("Leállás: " + msg)

require(root.is_dir() and config.is_dir(), "Hiányzó Midea vagy konfigurációs mappa.")
lock = os.open(root, os.O_RDONLY)
fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
backup = config / "midea-backups"
require(not backup.is_symlink(), "A mentési mappa szimbolikus link.")
allowed = {"sensor.py", "translations/en.json", "translations/hu.json"}
def read(name):
    p = root / name
    require(name in allowed and p.resolve() == p and p.is_file(), f"Hibás útvonal: {name}")
    return p.read_bytes()

def digest(data):
    return hashlib.sha256(data).hexdigest()

def validate(name, data):
    if name == "sensor.py":
        compile(data, name, "exec")
    else:
        json.loads(data)

def write(p, data):
    info = p.stat()
    with tempfile.NamedTemporaryFile(dir=p.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fchown(f.fileno(), info.st_uid, info.st_gid)
            os.fchmod(f.fileno(), info.st_mode & 0o777)
            os.fsync(f.fileno())
            f.close()
            os.replace(tmp, p)
        finally:
            tmp.unlink(missing_ok=True)

a, c, t = "outdoor_ambient_temperature", "outdoor_coil_temperature", "outdoor_temperature"
def block(key, label):
    return f'''    MideaSensorEntityDescription(
        key="{key}",
        translation_key="{label}",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
'''

def plan():
    before, after = {}, {}
    name = "sensor.py"
    data = read(name)
    src = data.decode()
    labels = {a: [], c: []}
    for node in ast.walk(ast.parse(src)):
        if not isinstance(node, ast.Call):
            continue
        kw = {k.arg: getattr(k.value, "value", None) for k in node.keywords}
        if kw.get("key") in labels:
            labels[kw["key"]].append(kw.get("translation_key"))
    if labels == {a:[a], c:[c]}:
        print("A két szenzorkulcs már helyes. Nincs módosítás.")
        return {}, {}
    old = block(a,t)
    require(labels == {a:[t], c:[]} and src.count(old)==1 and c not in src,
            "Eltérő sensor.py. Kézi ellenőrzés szükséges.")
    before[name] = data
    after[name] = src.replace(old, block(a,a)+block(c,c)).encode()
    for lang, names in [
        ("en", ("Outdoor ambient temperature", "Outdoor coil temperature")),
        ("hu", ("Kültéri levegő hőmérséklete", "Kültéri hőcserélő hőmérséklete"))]:
        name = f"translations/{lang}.json"
        if lang == "hu" and not (root/name).exists():
            print("Nincs hu.json, a magyar fordítás kimarad.")
            continue
        data = read(name)
        obj = json.loads(data)
        sensors = obj["entity"]["sensor"]
        require(isinstance(sensors,dict) and (lang=="hu" or t in sensors), "Eltérő fordítás: "+name)
        changed = False
        for key, title in zip((a,c), names):
            if key not in sensors:
                sensors[key] = {"name":title}
                changed = True
            else:
                require(isinstance(sensors[key].get("name"),str), "Hibás kulcs: "+key)
        if changed:
            before[name] = data
            after[name] = (json.dumps(obj, ensure_ascii=False, indent=2)+"\n").encode()
    return before, after

if mode == "--restore":
    marker = backup/"latest.json"
    require(marker.is_file() and not marker.is_symlink(), "Nincs korábbi mentés.")
    meta = json.loads(marker.read_bytes())
    require(meta["core"] == core, "Másik Core-verzióból származó mentés.")
    folder = backup/meta["dir"]
    require(folder.resolve().parent == backup and folder.resolve()==folder, "Hibás mentési útvonal.")
    before, after = {}, {}
    for name, hashes in meta["files"].items():
        data = read(name)
        saved = folder/name
        require(saved.resolve()==saved, "Hibás mentési fájl.")
        original = saved.read_bytes()
        require(digest(original)==hashes[0] and digest(data) in hashes, "Megváltozott fájl: "+name)
        if data != original:
            before[name], after[name] = data, original
else:
    before, after = plan()
if not after:
    sys.exit(0)
for name, data in after.items():
    validate(name, data)
    print("Érintett fájl:", name)
if mode == "--check":
    print("Alkalmazható. Nem történt írás.")
    sys.exit(0)
if mode == "--apply":
    backup.mkdir(mode=0o700, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix=core+"-",dir=backup))
    meta = {"core":core, "dir":folder.name, "files":{}}
    for name, data in before.items():
        p = folder/name
        p.parent.mkdir(exist_ok=True)
        p.write_bytes(data)
        require(p.read_bytes()==data, "Mentési hiba.")
        meta["files"][name] = [digest(data),digest(after[name])]
    marker = folder/"manifest.json"
    marker.write_text(json.dumps(meta))
    marker.replace(backup/"latest.json")
    print("Mentés a Core-ban:", folder, flush=True)
done = []
try:
    for name in sorted(after, key=lambda n:n=="sensor.py"):
        require(read(name)==before[name], "Időközben változott: "+name)
        write(root/name, after[name])
        done.append(name)
        require(read(name)==after[name], "Írási hiba: "+name)
except BaseException:
    for name in reversed(done):
        write(root/name, before[name])
    raise
print("Sikeres művelet. Indítsd újra a Core-t: ha core restart")
PY
