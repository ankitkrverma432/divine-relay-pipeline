import io, json, os, time, requests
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
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]

def save_doc(drive, folder_id, name, text):
    meta = {
        "name": name,
        "parents": [folder_id],
        "mimeType": "application/vnd.google-apps.document",
    }
    media = MediaIoBaseUpload(io.BytesIO((text or "").encode("utf-8")), mimetype="text/plain")
    drive.files().create(body=meta, media_body=media, fields="id").execute()
    print(f"Saved: {name}")
    time.sleep(1.5)

def main():
    ep = os.environ["EPISODE"]
    title = os.environ["EP_TITLE"]
    outline = os.environ["EP_OUTLINE"]
    drive = get_drive()

    v1 = ask_llm(f"You are Bot 1 (Writer). English only. ~1,800-2,000 words for {ep} ({title}). Outline: {outline}")
    save_doc(drive, FOLDERS["WRITER"], f"{ep}_v1_2000", v1)

    notes = ask_llm(f"You are Bot 2 (Editor). English only. Trim notes to ~1,500 words:\n{v1}")
    save_doc(drive, FOLDERS["EDITOR"], f"{ep}_EDITOR_NOTES", notes)

    v2 = ask_llm(f"You are Bot 1 (Writer). English only. Apply notes to ~1,400-1,500 words:\n{v1}\n\nNotes:\n{notes}")
    save_doc(drive, FOLDERS["WRITER"], f"{ep}_v2_1500", v2)

    reader = ask_llm(f"You are Bot 3 (Reader). English only. Weak points & verdict:\n{v2}")
    save_doc(drive, FOLDERS["READER"], f"{ep}_READER_NOTES", reader)

    v3 = ask_llm(f"You are Bot 1 (Writer). English only. Strictly 700-1,000 words (~900):\n{v2}\n\nNotes:\n{reader}")
    save_doc(drive, FOLDERS["WRITER"], f"{ep}_v3_900", v3)

    final_out = ask_llm(f"You are Bot 4 (Approver). English only. First line APPROVED or REJECTED, then story:\n{v3}")
    target = FOLDERS["FINAL"] if final_out.strip().upper().startswith("APPROVED") else FOLDERS["HOLD"]
    suffix = "_FINAL" if target == FOLDERS["FINAL"] else "_HOLD_v1"
    save_doc(drive, target, f"{ep}{suffix}", final_out)

if __name__ == "__main__":
    main()
