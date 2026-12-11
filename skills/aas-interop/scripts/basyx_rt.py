"""Read an AAS document with the Eclipse BaSyx Python SDK and write it back (same format), the way an application
using the SDK's documented entry points does it. Runs inside the skill's own venv (.venv = BaSyx 2.x for AAS 3.1,
.venv-basyx1 = BaSyx 1.x for AAS 3.0); called by aasinterop.adapters as a subprocess.

    python basyx_rt.py --in <file> --fmt json|xml|aasx --out <file> [--spec xml|json]

Default (failsafe) mode, as an application gets it: the SDK logs what it cannot read and skips it. Every log
record of level WARNING or above is returned. Prints one JSON object on stdout:
    {"ok": bool, "version": "...", "messages": [...], "objects": n, "error": "..."}
"""
import argparse
import io
import json
import logging
import sys
from importlib.metadata import version


class Capture(logging.Handler):
    def __init__(self):
        super().__init__(logging.WARNING)
        self.messages = []

    def emit(self, record):
        if len(self.messages) < 200:
            self.messages.append("%s: %s" % (record.levelname, record.getMessage()[:400]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--fmt", required=True, choices=["json", "xml", "aasx"])
    ap.add_argument("--out", required=True)
    ap.add_argument("--spec", default="xml", choices=["json", "xml"], help="AASX only: serialisation of the spec part to write (same as the input's)")
    a = ap.parse_args()
    cap = Capture()
    logging.getLogger().addHandler(cap)
    logging.getLogger().setLevel(logging.WARNING)
    res = {"ok": False, "version": version("basyx-python-sdk"), "messages": cap.messages, "objects": 0}
    try:
        from basyx.aas import model
        from basyx.aas.adapter import aasx
        from basyx.aas.adapter.json import read_aas_json_file, write_aas_json_file
        from basyx.aas.adapter.xml import read_aas_xml_file, write_aas_xml_file
        if a.fmt == "json":
            with open(a.inp, "r", encoding="utf-8-sig") as f:
                store = read_aas_json_file(f)
            res["objects"] = len(store)
            with open(a.out, "w", encoding="utf-8") as f:
                write_aas_json_file(f, store)
        elif a.fmt == "xml":
            with open(a.inp, "rb") as f:
                store = read_aas_xml_file(f)
            res["objects"] = len(store)
            with open(a.out, "wb") as f:
                write_aas_xml_file(f, store)
        else:
            store = getattr(model, "DictIdentifiableStore", None)() if hasattr(model, "DictIdentifiableStore") else model.DictObjectStore()
            files = aasx.DictSupplementaryFileContainer()
            with aasx.AASXReader(a.inp) as reader:
                reader.read_into(store, files)
                thumb = reader.get_thumbnail()
                core = reader.get_core_properties()
            spec_json = a.spec == "json"
            res["objects"] = len(store)
            with aasx.AASXWriter(a.out) as writer:
                writer.write_all_aas_objects("/aasx/data.json" if spec_json else "/aasx/data.xml", store, files, write_json=spec_json)
                writer.write_core_properties(core)
                if thumb is not None:
                    writer.write_thumbnail("/aasx/thumbnail.png", bytearray(thumb), "image/png")
        res["ok"] = True
    except Exception as e:  # noqa: BLE001
        res["error"] = "%s: %s" % (type(e).__name__, str(e)[:500])
    print(json.dumps(res))


if __name__ == "__main__":
    main()
