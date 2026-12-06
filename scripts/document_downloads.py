"""Téléchargement des exports depuis le navigateur, sans écriture sur le serveur."""

from base64 import b64encode
import json


def download_script(files: list[tuple[str, bytes, str]], request_id: str) -> str:
    """Une demande explicite déclenche chaque fichier une seule fois par navigateur."""
    payload = json.dumps({
        "id": request_id,
        "files": [{"name": name, "data": b64encode(data).decode("ascii"), "mime": mime}
                  for name, data, mime in files],
    }).replace("<", "\\u003c")
    return """<!doctype html><meta charset="utf-8"><script>
(() => {
  const request = PAYLOAD;
  const key = 'cantus-download-' + request.id;
  try {
    if (sessionStorage.getItem(key)) return;
    sessionStorage.setItem(key, 'started');
  } catch (_) { /* Le téléchargement reste possible sans stockage navigateur. */ }
  request.files.forEach((file, index) => setTimeout(() => {
    const bytes = Uint8Array.from(atob(file.data), character => character.charCodeAt(0));
    const url = URL.createObjectURL(new Blob([bytes], {type: file.mime}));
    const link = document.createElement('a');
    link.href = url;
    link.download = file.name;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  }, index * 400));
})();
</script>""".replace("PAYLOAD", payload)
