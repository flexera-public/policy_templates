# Flexera Credential Key Rotation

An interactive, step-by-step wizard that replaces the key (refresh token) stored in your Flexera automation credentials with a newly generated one. It is designed for non-technical users and requires nothing beyond what is already installed: a default Python 3 installation (Mac/Linux), or the Windows PowerShell that ships with Windows (no extra packages or modules either way).

There are two versions of the wizard that behave identically:

| Script | Intended for | Requires |
| --- | --- | --- |
| `rotate_flexera_credentials.py` | macOS and Linux | Python 3.6 or later (the Python 3 included with the macOS Command Line Tools works) |
| `rotate_flexera_credentials.ps1` | Windows | Windows PowerShell 5.1 or later (PowerShell 7 also works) |

## What It Does

1. Shows how to generate a new refresh token in Flexera One, then securely prompts for it (the input is hidden). The region (North America, Europe, or Asia Pacific) is detected automatically from the token.
1. Finds the organizations you have access to. If there is only one, it is used automatically and shown to you; if there are several, you are asked to pick one from a list. Long lists show the first 20 and can be searched by typing part of a name, or `id:` followed by an organization ID.
1. Scans every project in the selected organization for automation credentials tagged `provider=flexera`, lists them with their project, and lets you pick which ones to update (`all`, `1,3`, or `2-4`).
1. After you confirm, replaces the key in each selected credential. The name, description, tags, token URL, scopes, and all other settings are left exactly as they were. Each credential is read back after the update to confirm that nothing else changed.
1. Shows a summary (updated, needs checking, skipped, or failed) and saves a record of what was done to `flexera-key-rotation-<timestamp>.log` in your home folder. The record never contains any keys.
1. Waits for you to press Enter before closing, so the window stays open if the script was launched by double-clicking it.

Nothing is changed until you confirm, and you can exit at any time with `q` or Ctrl+C. The script exits with a non-zero status code if any credential failed to update.

## Usage

Open a terminal (or PowerShell on Windows) in the folder that contains the script, or use the full path to the script as shown below. The commands assume you are in the root of the `policy_templates` repository.

### Windows

Run this from PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\key_management\rotate_flexera_credentials.ps1
```

The `-ExecutionPolicy Bypass` option applies to that one run only and lets Windows run the script even if scripts are normally restricted. If Windows blocks a downloaded copy of the file, run `Unblock-File .\rotate_flexera_credentials.ps1` first (or right-click the file, choose **Properties**, and tick **Unblock**). You can also right-click the file and choose **Run with PowerShell**.

### macOS

macOS does not come with Python 3 until you install Apple's Command Line Tools, which include it. The wizard works with the version they provide.

1. Open the **Terminal** app (press Command + Space, type `Terminal`, and press Enter).
1. Check whether Python 3 is already available:

   ```bash
   python3 --version
   ```

   If it prints a version number (for example `Python 3.9.6`), skip to step 5. Otherwise, macOS will offer to install the Command Line Tools (or you can start the installation yourself in the next step).
1. Install the Command Line Tools:

   ```bash
   xcode-select --install
   ```

1. A window will ask you to confirm. Click **Install**, accept the license, and wait for the download and installation to finish (this can take several minutes). You do not need the full Xcode app.
1. Run the wizard:

   ```bash
   python3 tools/key_management/rotate_flexera_credentials.py
   ```

If the Command Line Tools installation fails with a message that the software cannot be found, check your internet connection and try again, or download them from the [Apple Developer downloads page](https://developer.apple.com/download/all/) (a free Apple ID is required).

### Linux

Most Linux distributions already include Python 3. Check with `python3 --version`. If it is missing, install it with your package manager, for example `sudo apt install python3` (Debian/Ubuntu) or `sudo dnf install python3` (Fedora/RHEL). Then run the wizard:

```bash
python3 tools/key_management/rotate_flexera_credentials.py
```

### Options

The PowerShell version accepts these switches: `-NoColor` (disable colors), `-Ascii` (plain characters instead of box-drawing symbols, useful for old consoles), and `-DebugTrace` (print a full error trace if something unexpected happens). The Python version uses `--debug` for the latter.

## Generating a New Token

The wizard displays these instructions, but in short: sign in to Flexera One, open **API Credentials** from your user menu, and choose **Generate Refresh Token**. See [Generating a Refresh Token](https://docs.flexera.com/flexera-one/flexera-api/working-with-the-flexera-one-api/generating-a-refresh-token) for details.

The same token is used to sign in to the API and is saved as the new key in the selected credentials. Flexera calls it a "refresh token"; it is not the short-lived "access token" that Flexera uses behind the scenes. Do not delete it from Flexera One afterwards, or those credentials will stop working. Once everything is confirmed working, you may delete your previous token.

## Notes

- Only project-level credentials are used. Organization-level and global credentials are never read or changed.
- Projects your user cannot access are skipped, and the wizard tells you how many.
- Only credentials that use the OAuth2 `refresh_token` grant type are listed and updated. Other Flexera-tagged credentials (for example, service account credentials) are not shown, and the wizard tells you how many were left out.
- Credentials with a "client user" configured are also left out, because the associated secret cannot be read back from the API and would be lost by an update. Update those manually in Flexera One.
- A credential's `expirationDate` tag (if present) is not changed by the wizard and may need to be updated manually after rotating.
- Credentials that fail to update keep their previous key and can be retried by running the wizard again.
- If a credential is marked "check" in the summary, the key was sent but the follow-up verification found something unexpected; review it in Flexera One.
- If your computer cannot verify Flexera's security certificate, you may be on a company network that inspects secure traffic; ask your IT team for help. Flexera also notes that Windows Server 2012 R2 lacks the ciphers required by the `login.flexera.*` hosts.
- Refresh tokens are rate limited (50 requests per minute) and are revoked by Flexera after one year of non-use.
- Set the `NO_COLOR` environment variable (or use `-NoColor` with the PowerShell version) to disable colors. Pass `--debug` (Python) or `-DebugTrace` (PowerShell) to print a full error trace if something unexpected happens.

## API Reference

The script uses the [Flexera Credentials API v2](https://developer.flexera.com/docs/api/cred/v2) (project-level endpoints) along with the Flexera IAM API (to look up your organizations and their projects) and the Flexera OIDC token endpoint.
