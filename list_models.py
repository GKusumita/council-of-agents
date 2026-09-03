import yaml, urllib.request, json

with open('config/settings.yaml') as f:
    s = yaml.safe_load(f)

key = s.get('api', {}).get('openrouter', {}).get('key', '')

req = urllib.request.Request(
    'https://openrouter.ai/api/v1/models',
    headers={'Authorization': f'Bearer {key}'}
)

with urllib.request.urlopen(req, timeout=10) as r:
    data = json.loads(r.read())
    for m in data.get('data', []):
        mid = m.get('id', '')
        if any(k in mid.lower() for k in ['claude', 'sonnet', 'gpt', 'haiku']):
            print(mid)
