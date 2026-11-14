"""Register a complete public data directory in a new stage-9 intake task."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from rsi_atlas.core.external_assets import register_external_asset, ExternalAssets
from rsi_atlas.core.inputs import check_id
from rsi_atlas.core.pipeline import public_protocol
from rsi_atlas.core.storage import read_json, sha, write_json
from rsi_atlas.packages import fresh

p = argparse.ArgumentParser()
for name in ['task', 'asset-id', 'paper-id', 'source']: p.add_argument('--' + name, required=True)
a = p.parse_args()
task = Path(a.task).resolve(); check_id(a.asset_id)
if (task / 'release_manifest.json').exists(): raise ValueError('Do not register new assets in a frozen release')
protocol = read_json(task / 'private/protocol.json')
if read_json(task / 'public/protocol.json') != public_protocol(protocol): raise ValueError('Public protocol mismatch')
if a.asset_id not in protocol['public_asset_ids']: raise ValueError('Declare asset_id in both protocols before registration')
target = fresh(task / 'public/assets' / a.asset_id / 'EXTERNAL_ASSET.json')
descriptor = register_external_asset(task / 'private', {'asset_id': a.asset_id, 'paper_id': a.paper_id,
    'kind': 'data', 'visibility': 'public'}, Path(a.source))
write_json(target, descriptor)
records = ExternalAssets(task / 'private', {}).records()
write_json(task / 'private/public_external_assets.json', {
    'asset_ids': [key for key, value in records.items() if value['visibility'] == 'public'],
    'binding_sha256': sha(task / 'private/external_assets/binding.json'),
    'protocol_sha256': sha(task / 'private/protocol.json')})
print('Registered full read-only data identity: ' + descriptor['content_manifest_sha256'])
