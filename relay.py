import io, json, os, re, time, requests
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload

OPENROUTER_API_KEY = os.environ["OPENROUTER_API_KEY"]
MODEL = "openrouter/free"

FOLDERS = {
    "WRITER": "19XBUH39Yc9JdwZ7V0xteAQ0VX7mzYLBC",
    "EDITOR": "1reibipl9w2l6IU_jNwFNEWvtwwcNR-v3",
    "READER": "1pj5f-aPecA_Ra13uiJns5RqzIt291EAE",
    "FINAL":  "1A6n3JGJrOYwhBW2HVSmFBpbx2tvWqf2x",
    "HOLD":   "1G3-tYThMYSA8uhdfc9Rnen5KNAXTMEZy",
    "FIX":    "1-JiMKBUjEtbLXS09Q2dHRWXo6Zdozm_W",
}

def get_drive():
    info = json.loads(os.environ["GDRIVE_SA_JSON"])
    creds = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/drive.file"]
    )
    return build("drive", "v3", credentials=creds)

def ask_llm(prompt):
    for attempt in range(3):
        r = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                "HTTP-Referer": "https://github.com",
                "X-Title": "Novel Relay Pipeline",
            },
            json={
                "model": MODEL,
                "messages": [
                    {"role": "system", "content": "Always write in natural, fluent English only. Never use Hindi or Hinglish."},
                    {"role": "user", "content": prompt},
                ],
            },
            timeout=180,
        )
        if r.status_code in (429, 502, 503, 504) and attempt < 2:
            time.sleep(5 * (attempt + 1))
            continue
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]

def find_doc_text(drive, folder_id, name):
    q = f"'{folder_id}' in parents and name = '{name}' and trashed = false"
    res = drive.files().list(q=q, fields="files(id, mimeType)", pageSize=1).execute()
    files = res.get("files", [])
    if not files:
        return None
    f = files[0]
    if f["mimeType"] == "application/vnd.google-apps.document":
        data = drive.files().export(fileId=f["id"], mimeType="text/plain").execute()
        return data.decode("utf-8", errors="replace")
    data = drive.files().get_media(fileId=f["id"]).execute()
    return data.decode("utf-8", errors="replace")

def save_doc(drive, folder_id, name, text):
    existing = find_doc_text(drive, folder_id, name)
    if existing is not None:
        print(f"Skip (exists): {name}")
        return existing
    meta = {
        "name": name,
        "parents": [folder_id],
        "mimeType": "application/vnd.google-apps.document",
    }
    media = MediaIoBaseUpload(io.BytesIO((text or "").encode("utf-8")), mimetype="text/plain")
    drive.files().create(body=meta, media_body=media, fields="id").execute()
    print(f"Saved: {name}")
    time.sleep(1.5)
    return text

def parse_ep_num(ep_str):
    m = re.search(r"(\d+)", ep_str or "1")
    return int(m.group(1)) if m else 1

def run_episode(drive, ep_num, series_premise, prev_cliffhanger):
    ep = f"EP{ep_num:02d}"
    print(f"=== Starting {ep} ===")

    outline_name = f"{ep}_OUTLINE"
    outline = find_doc_text(drive, FOLDERS["WRITER"], outline_name)
    if not outline:
        outline = ask_llm(
            f"You are Bot 0 (Outliner). English only. Write a crisp scene-by-scene outline for {ep} "
            f"with a strong hook and cliffhanger.\nSeries premise: {series_premise}\nPrevious cliffhanger: {prev_cliffhanger}"
        )
        save_doc(drive, FOLDERS["WRITER"], outline_name, outline)

    v1_name = f"{ep}_v1_2000"
    v1 = find_doc_text(drive, FOLDERS["WRITER"], v1_name)
    if not v1:
        v1 = ask_llm(f"You are Bot 1 (Writer). English only. ~1,800-2,000 words draft for {ep}. Outline:\n{outline}")
        save_doc(drive, FOLDERS["WRITER"], v1_name, v1)

    notes_name = f"{ep}_EDITOR_NOTES"
    notes = find_doc_text(drive, FOLDERS["EDITOR"], notes_name)
    if not notes:
        notes = ask_llm(f"You are Bot 2 (Editor). English only. Notes to trim to ~1,500 words:\n{v1}")
        save_doc(drive, FOLDERS["EDITOR"], notes_name, notes)

    v2_name = f"{ep}_v2_1500"
    v2 = find_doc_text(drive, FOLDERS["WRITER"], v2_name)
    if not v2:
        v2 = ask_llm(f"You are Bot 1 (Writer). English only. Apply notes to ~1,400-1,500 words:\n{v1}\n\nNotes:\n{notes}")
        save_doc(drive, FOLDERS["WRITER"], v2_name, v2)

    reader_name = f"{ep}_READER_NOTES"
    reader = find_doc_text(drive, FOLDERS["READER"], reader_name)
    if not reader:
        reader = ask_llm(f"You are Bot 3 (Reader). English only. Weak points & verdict:\n{v2}")
        save_doc(drive, FOLDERS["READER"], reader_name, reader)

    v3_name = f"{ep}_v3_900"
    v3 = find_doc_text(drive, FOLDERS["WRITER"], v3_name)
    if not v3:
        v3 = ask_llm(f"You are Bot 1 (Writer). English only. Strictly 700-1,000 words (~900):\n{v2}\n\nNotes:\n{reader}")
        save_doc(drive, FOLDERS["WRITER"], v3_name, v3)

    final_name = f"{ep}_FINAL"
    hold_name = f"{ep}_HOLD_v1"
    if not find_doc_text(drive, FOLDERS["FINAL"], final_name) and not find_doc_text(drive, FOLDERS["HOLD"], hold_name):
        final_out = ask_llm(f"You are Bot 4 (Approver). English only. First line APPROVED or REJECTED, then story:\n{v3}")
        if final_out.strip().upper().startswith("APPROVED"):
            save_doc(drive, FOLDERS["FINAL"], final_name, final_out)
        else:
            save_doc(drive, FOLDERS["HOLD"], hold_name, final_out)

    cliff = ask_llm(f"Extract the single final cliffhanger sentence in English from this draft:\n{v3[-1500:]}")
    return cliff.strip()

def main():
    start_num = parse_ep_num(os.environ.get("START_EPISODE", "EP01"))
    count = max(1, int(os.environ.get("EP_COUNT", "1")))
    premise = os.environ.get("SERIES_PREMISE", "Dark fantasy/action serial.")
    cliff = os.environ.get("INITIAL_CLIFFHANGER", "None (Episode 1 start).")

    drive = get_drive()
    for n in range(start_num, start_num + count):
        cliff = run_episode(drive, n, premise, cliff)

if __name__ == "__main__":
    main()
