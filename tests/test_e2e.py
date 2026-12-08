"""Runs the whole Actor locally against the fixtures, with the network replaced by a mock."""

import json
import os
import subprocess
import sys
from pathlib import Path


def run_actor(tmp_path: Path, actor_input: dict):
    storage = tmp_path / "storage"
    (storage / "key_value_stores" / "default").mkdir(parents=True)
    (storage / "key_value_stores" / "default" / "INPUT.json").write_text(json.dumps(actor_input))
    env = dict(os.environ, APIFY_LOCAL_STORAGE_DIR=str(storage), CRAWLEE_STORAGE_DIR=str(storage),
               APIFY_PURGE_ON_START="false", CRAWLEE_PURGE_ON_START="false")
    root = Path(__file__).parent.parent
    proc = subprocess.run([sys.executable, "-m", "tests.mocked_run"], cwd=root, env=env, capture_output=True,
                          text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr[-3000:]
    items = [json.loads(f.read_text()) for f in sorted((storage / "datasets" / "default").glob("0*.json"))]
    output = json.loads((storage / "key_value_stores" / "default" / "OUTPUT").read_text())
    return items, output


def test_full_run(tmp_path):
    items, output = run_actor(tmp_path, {
        "websites": ["bottegarossi.it", "https://nordicsocks.com", "blocked.example.com", "nowhere.invalid",
                     "BOTTEGAROSSI.IT", "", "localhost"],
        "maxExtraPages": 2,
    })
    by = {i["inputUrl"]: i for i in items}
    assert set(by) == {"bottegarossi.it", "https://nordicsocks.com", "blocked.example.com", "nowhere.invalid"}
    woo = by["bottegarossi.it"]
    assert woo["ok"] and woo["url"] == "https://www.bottegarossi.it/" and woo["domain"] == "bottegarossi.it"
    assert "Stripe" in woo["paymentProviders"] and len(woo["pagesScanned"]) == 2
    assert woo["languages"] == ["PHP"]
    shop = by["https://nordicsocks.com"]
    assert shop["privacy"]["trackingCookiesSetByServer"] == ["_fbp"]
    assert by["blocked.example.com"]["error"].startswith("Blocked")
    assert by["nowhere.invalid"]["error"].startswith("Could not connect")
    assert output == {"websitesRequested": 4, "websitesScanned": 2, "websitesFailed": 2,
                      "spendingLimitReached": False}


def test_no_input_fails(tmp_path):
    storage = tmp_path / "storage"
    (storage / "key_value_stores" / "default").mkdir(parents=True)
    (storage / "key_value_stores" / "default" / "INPUT.json").write_text(json.dumps({"websites": []}))
    env = dict(os.environ, APIFY_LOCAL_STORAGE_DIR=str(storage), CRAWLEE_STORAGE_DIR=str(storage))
    proc = subprocess.run([sys.executable, "-m", "tests.mocked_run"], cwd=Path(__file__).parent.parent, env=env,
                          capture_output=True, text=True, timeout=120)
    assert proc.returncode != 0


SCHEMA_INPUT = {"websites": ["bottegarossi.it", "https://nordicsocks.com", "blocked.example.com", "nowhere.invalid"]}


def test_items_match_declared_schema(tmp_path):
    import jsonschema
    schema = json.loads((Path(__file__).parent.parent / ".actor" / "dataset_schema.json").read_text())["fields"]
    items, _ = run_actor(tmp_path, SCHEMA_INPUT)
    assert items
    for item in items:
        jsonschema.validate(item, schema)
