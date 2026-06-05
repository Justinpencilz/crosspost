"""Adapter for Facebook Pages via the Graph API."""

import json
import mimetypes
import os
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

import urllib.request
import urllib.error

from . import BaseAdapter, PostResult


class FacebookAdapter(BaseAdapter):
    """Post to Facebook Pages using the Graph API."""

    name = "facebook"

    FB_API = "https://graph.facebook.com"

    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.page_id = config.get("page_id", "")
        self.page_token = config.get("page_access_token", "")
        self.api_version = config.get("api_version", "v21.0")

    def _api_url(self, endpoint: str) -> str:
        """Build full Graph API URL."""
        return f"{self.FB_API}/{self.api_version}/{endpoint}"

    def _request(self, method: str, url: str, data: Optional[Dict] = None,
                 files: Optional[Dict] = None) -> Dict:
        """Make a request to the Graph API."""
        try:
            if files:
                # Multipart upload for media
                import http.client
                boundary = "----WebKitFormBoundary7MA4YWxkTrZu0gW"

                body = b""
                if data:
                    for key, val in data.items():
                        body += f"--{boundary}\r\n".encode()
                        body += f'Content-Disposition: form-data; name="{key}"\r\n\r\n'.encode()
                        body += f"{val}\r\n".encode()

                for field, filepath in files.items():
                    filename = os.path.basename(filepath)
                    with open(filepath, "rb") as f:
                        file_bytes = f.read()
                    body += f"--{boundary}\r\n".encode()
                    ct = mimetypes.guess_type(filepath)[0] or "application/octet-stream"
                    body += f'Content-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'.encode()
                    body += f"Content-Type: {ct}\r\n\r\n".encode()
                    body += file_bytes + b"\r\n"

                body += f"--{boundary}--\r\n".encode()

                req = urllib.request.Request(
                    url,
                    data=body,
                    headers={
                        "Content-Type": f"multipart/form-data; boundary={boundary}",
                    }, method=method
                )
            elif data:
                encoded = urlencode(data).encode()
                req = urllib.request.Request(url, data=encoded, method=method)
            else:
                req = urllib.request.Request(url, method=method)

            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.loads(resp.read().decode())

        except urllib.error.HTTPError as e:
            try:
                err_body = json.loads(e.read().decode())
                msg = err_body.get("error", {}).get("message", str(e))
            except Exception:
                msg = str(e)
            return {"error": {"message": msg}}
        except Exception as e:
            return {"error": {"message": str(e)}}

    def post_text(self, text: str) -> PostResult:
        url = self._api_url(f"{self.page_id}/feed")
        data = {
            "message": text,
            "access_token": self.page_token,
        }
        result = self._request("POST", url, data=data)

        if "error" in result:
            return PostResult("facebook", False,
                              error=result["error"].get("message", str(result["error"])))

        post_id = result.get("id", "")
        return PostResult("facebook", True, post_id=post_id,
                          url=f"https://facebook.com/{post_id}")

    def post_image(self, text: str, image_paths: List[str]) -> PostResult:
        """Post one or more images. Multi-image = album post."""
        if len(image_paths) == 1:
            return self._post_single_image(text, image_paths[0])
        else:
            return self._post_album(text, image_paths)

    def _post_single_image(self, text: str, image_path: str) -> PostResult:
        url = self._api_url(f"{self.page_id}/photos")
        data = {
            "message": text,
            "access_token": self.page_token,
        }
        files = {"source": image_path}
        result = self._request("POST", url, data=data, files=files)

        if "error" in result:
            return PostResult("facebook", False,
                              error=result["error"].get("message", str(result["error"])))

        post_id = result.get("id", "")
        return PostResult("facebook", True, post_id=post_id,
                          url=f"https://facebook.com/photo.php?fbid={post_id}")

    def _post_album(self, text: str, image_paths: List[str]) -> PostResult:
        """Post multiple images as a Facebook album."""
        # First create the album
        album_url = self._api_url(f"{self.page_id}/albums")
        album_data = {
            "name": text[:100] if text else "CrossPost Album",
            "message": text,
            "access_token": self.page_token,
        }
        album_result = self._request("POST", album_url, data=album_data)

        if "error" in album_result:
            return PostResult("facebook", False,
                              error=album_result["error"].get("message", str(album_result["error"])))

        album_id = album_result.get("id", "")
        uploaded = 0

        # Add each photo to the album
        for img_path in image_paths:
            photo_url = self._api_url(f"{album_id}/photos")
            photo_data = {"access_token": self.page_token}
            # Only first photo gets the message
            files = {"source": img_path}
            photo_result = self._request("POST", photo_url, data=photo_data, files=files)
            if "error" not in photo_result:
                uploaded += 1

        return PostResult("facebook", True, post_id=album_id,
                          url=f"https://facebook.com/media/set/?set=a.{album_id}",
                          data={"uploaded_photos": uploaded})

    def post_video(self, text: str, video_path: str,
                   thumbnail_path: Optional[str] = None) -> PostResult:
        url = self._api_url(f"{self.page_id}/videos")
        data = {
            "description": text,
            "access_token": self.page_token,
        }
        files = {"source": video_path}

        result = self._request("POST", url, data=data, files=files)

        if "error" in result:
            return PostResult("facebook", False,
                              error=result["error"].get("message", str(result["error"])))

        video_id = result.get("id", "")
        return PostResult("facebook", True, post_id=video_id,
                          url=f"https://facebook.com/watch/?v={video_id}")

    def validate_config(self) -> List[str]:
        errors = []
        if not self.page_id:
            errors.append("Facebook: page_id is required")
        if not self.page_token:
            errors.append("Facebook: page_access_token is required")
        return errors