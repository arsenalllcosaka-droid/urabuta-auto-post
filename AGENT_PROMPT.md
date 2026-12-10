# Daily Auto-Post Agent

## Goal
Check the 裏蓋チャンネル YouTube channel for new videos, then for each new video:
1. Create a published note.com article (text + YouTube embed, urabuta_ch account)
2. Create a watchwiki.jp article with images from Google Drive

## Step-by-step

### 1. Setup
```bash
pip install -r requirements.txt 2>&1 | tail -5
```

### 2. Read state files from Google Drive
Use Google Drive MCP to read these files. Search for them in the folder named `urabuta-auto-post`.

Files to download to `/tmp/auto_state/`:
- `state.json` → `/tmp/auto_state/state.json`
- `merged_plan.json` → `/tmp/auto_state/merged_plan.json`
- `drive_folders.json` → `/tmp/auto_state/drive_folders.json`
- `cookies.json` → `/tmp/auto_state/cookies.json` (note.com auth)

Create `/tmp/auto_state/` directory. Use Drive MCP `search_files` to find each file, then `read_file_content` or `download_file_content` to get the data.

### 3. Run the daily script
```bash
mkdir -p /tmp/auto_state/images
python run_daily.py --state-dir /tmp/auto_state --cookies /tmp/auto_state/cookies.json
```

If this outputs "Nothing new. Done." — skip to step 7.

### 4. For each new video group: download Drive images
When `run_daily.py` reports new groups to process, re-run with `--dry-run` first to see group list, then:

For each group's model (e.g., model="116500LN"), look up the folder ID in `drive_folders.json`.  
Use Drive MCP to list image files in that folder and download them to `/tmp/auto_state/images/<model_slug>/`.

Then run without `--dry-run`.

### 5. Upload updated state to Drive
After `run_daily.py` completes, it writes `/tmp/auto_state/state_updated.json`.

Use Drive MCP `update_file` to overwrite the `state.json` in the Drive `urabuta-auto-post` folder with the new content.

### 6. Report
Print a summary:
- Number of new videos processed
- note.com URLs created
- watchwiki URLs created  
- Any errors

## Important notes
- **cookies.json expires** every ~2 months. If note.com API returns 401/403, the cookies need refreshing. Report this clearly.
- **New brands/series** need new watchwiki categories — `run_daily.py` handles this automatically.
- **Video title format** is typically: `BRAND　SERIES　MODEL` (全角spaces as separators).
- **Multiple videos per model** (same brand+series+model) should be grouped into one article.
- If a model already exists in watchwiki (search before creating), add the video embed instead of creating duplicate.
