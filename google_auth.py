"""
Council of Agents — Google Calendar OAuth Helper
Run this on your VPS to authenticate with Google Calendar.
Works entirely in the terminal — no browser needed on the VPS.

Usage:
    python3 google_auth.py
"""

import sys
import json
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.resolve()
sys.path.insert(0, str(PROJECT_ROOT))

CONFIG_DIR = PROJECT_ROOT / "config"
CREDENTIALS_PATH = CONFIG_DIR / "google-credentials.json"
TOKEN_PATH = CONFIG_DIR / "google-token.json"


def main():
    # Check credentials file exists
    if not CREDENTIALS_PATH.exists():
        print(f"\n  ERROR: Credentials file not found at:")
        print(f"    {CREDENTIALS_PATH}")
        print(f"\n  Download it from Google Cloud Console:")
        print(f"    APIs & Services → Credentials → Create Credentials → OAuth client ID → Desktop app")
        print(f"    Then copy the downloaded JSON to the path above.\n")
        sys.exit(1)

    # Load credentials to verify format
    with open(CREDENTIALS_PATH) as f:
        creds_data = json.load(f)

    if "installed" not in creds_data and "web" not in creds_data:
        print("\n  ERROR: Invalid credentials file. Expected OAuth Desktop app credentials.")
        print("  Make sure you downloaded the JSON from Google Cloud Console.\n")
        sys.exit(1)

    # Check if already authenticated
    if TOKEN_PATH.exists():
        print(f"\n  Token file already exists: {TOKEN_PATH}")
        overwrite = input("  Re-authenticate? (y/N): ").strip().lower()
        if overwrite != "y":
            print("  Keeping existing token.\n")
            sys.exit(0)

    print("\n  Google Calendar Authentication")
    print("  " + "=" * 50)

    # Build OAuth URL manually
    client_id = creds_data.get("installed", creds_data.get("web", {})).get("client_id", "")
    client_secret = creds_data.get("installed", creds_data.get("web", {})).get("client_secret", "")

    if not client_id or not client_secret:
        print("\n  ERROR: Could not find client_id or client_secret in credentials file.\n")
        sys.exit(1)

    redirect_uri = "urn:ietf:wg:oauth:2.0:oob"
    scope = "https://www.googleapis.com/auth/calendar"

    auth_url = (
        f"https://accounts.google.com/o/oauth2/v2/auth"
        f"?client_id={client_id}"
        f"&redirect_uri={redirect_uri}"
        f"&response_type=code"
        f"&scope={scope}"
        f"&access_type=offline"
        f"&prompt=consent"
    )

    print(f"\n  Step 1: Open this URL in any browser:\n")
    print(f"  {auth_url}\n")
    print(f"  Step 2: Log in with your Google account and grant permission.")
    print(f"  Step 3: Copy the authorization code shown on the page.\n")

    auth_code = input("  Paste the authorization code here: ").strip()

    if not auth_code:
        print("\n  No code entered. Aborting.\n")
        sys.exit(1)

    # Exchange code for token
    print("\n  Exchanging code for access token...")

    import urllib.request
    import urllib.parse

    token_url = "https://oauth2.googleapis.com/token"
    data = urllib.parse.urlencode({
        "code": auth_code,
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    }).encode()

    try:
        req = urllib.request.Request(token_url, data=data, method="POST")
        with urllib.request.urlopen(req) as response:
            token_data = json.loads(response.read().decode())
    except Exception as e:
        print(f"\n  ERROR: Failed to exchange code: {e}")
        print("  Make sure the code is valid and not expired.\n")
        sys.exit(1)

    if "error" in token_data:
        print(f"\n  ERROR: {token_data.get('error_description', token_data['error'])}\n")
        sys.exit(1)

    # Save token in the format google.oauth2.credentials expects
    from datetime import datetime, timedelta, timezone
    expiry = None
    if "expires_in" in token_data:
        expiry = (datetime.now(timezone.utc) + timedelta(seconds=token_data["expires_in"])).isoformat()

    token_for_file = {
        "token": token_data.get("access_token", ""),
        "refresh_token": token_data.get("refresh_token", ""),
        "token_uri": "https://oauth2.googleapis.com/token",
        "client_id": client_id,
        "client_secret": client_secret,
        "scopes": [scope],
        "expiry": expiry,
    }

    TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(TOKEN_PATH, "w") as f:
        json.dump(token_for_file, f, indent=2)

    print(f"\n  Token saved to: {TOKEN_PATH}")
    print(f"  Refresh token: {'YES (long-lived access)' if 'refresh_token' in token_data else 'NO (token will expire)'}")
    print(f"\n  Google Calendar is configured and ready to use!")
    print(f"  Try: python3 main.py  →  'what's on my schedule today?'\n")


if __name__ == "__main__":
    main()
