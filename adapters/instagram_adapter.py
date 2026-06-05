"""Adapter for Instagram Graph API (Business/Creator accounts)."""

import json
import mimetypes
import os
import time
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

import urllib.request
import urllib.error

from . import BaseAdapter, PostResult


class InstagramAdapter(BaseAdapter):
    """Post to Instagram Business/Creator accounts via the Instagram Graph API.

    Uses the container-based publishing flow:
    1. Create media container (POST /{ig-id}/media)
    2. Poll container status
    3. Publish container (POST /{ig-id}/media_publish)
    """

    name = "instagram"

    FB_API = "https://graph.facebook.com"

    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.account_id = config.get("business_account_id", "")
        self.page_token = config.get("page_access_token", "")
        self.api_version = config.get("api_version", "v21.0")

    def _api_url(self, endpoint: str) -> str:
        return f"{self.FB_API}/{self.api_version}/{endpoint}"

    def _request(self, method: str, url: str, data: Optional[Dict] = None,
                 files: Optional[Dict] = None) -> Dict:
        try:
            if files:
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
                    url, data=body,
                    headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
                    method=method
                )
            elif data:
                encoded = urlencode(data).encode()
                req = urllib.request.Request(url, data=encoded, method=method)
            else:
                req = urllib.request.Request(url, method=method)

            with urllib.request.urlopen(req, timeout=120) as resp:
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

    def _get_media_url(self, file_path: str) -> str:
        """For IG, we need media hosted at a URL. Upload via Facebook's
        media endpoint or use a publicly accessible URL."""
        # If it's a local file, upload to FB's temp storage first
        url = self._api_url(f"{self.account_id}/media")
        data = {
            "access_token": self.page_token,
        }
        files = {"source": file_path}
        result = self._request("POST", url, data=data, files=files)
        # This returns a media URL if successful
        return result.get("url", "")

    def post_text(self, text: str) -> PostResult:
        # Instagram requires media (image/video) for feed posts.
        # Text-only captions aren't possible. So we note this.
        return PostResult("instagram", False,
                          error="Instagram requires media (image or video) for feed posts. Use post_image() or post_video().")

    def post_image(self, text: str, image_paths: List[str]) -> PostResult:
        if not image_paths:
            return PostResult("instagram", False, error="No images provided")

        if len(image_paths) == 1:
            return self._post_single_image(text, image_paths[0])
        else:
            return self._post_carousel(text, image_paths)

    def _post_single_image(self, text: str, image_path: str) -> PostResult:
        # Step 1: Create media container
        url = self._api_url(f"{self.account_id}/media")
        data = {
            "image_url": image_path if image_path.startswith("http") else f"file://{os.path.abspath(image_path)}",
            "caption": text,
            "access_token": self.page_token,
        }
        result = self._request("POST", url, data=data)

        if "error" in result:
            return PostResult("instagram", False,
                              error=result["error"].get("message", str(result["error"])))

        container_id = result.get("id", "")

        # Step 2: Poll until container is ready
        if not self._wait_for_container(container_id):
            return PostResult("instagram", False,
                              error="Container status check failed")

        # Step 3: Publish
        return self._publish_container(container_id)

    def _post_carousel(self, text: str, image_paths: List[str]) -> PostResult:
        # Create individual child containers
        child_ids = []
        for img_path in image_paths[:10]:  # IG max 10 carousel items
            url = self._api_url(f"{self.account_id}/media")
            data = {
                "is_carousel_item": True,
                "image_url": img_path if img_path.startswith("http") else f"file://{os.path.abspath(img_path)}",
                "access_token": self.page_token,
            }
            result = self._request("POST", url, data=data)
            if "error" not in result:
                child_ids.append(result.get("id"))

        if not child_ids:
            return PostResult("instagram", False, error="Failed to create carousel children")

        # Create carousel container
        carousel_url = self._api_url(f"{self.account_id}/media")
        carousel_data = {
            "media_type": "CAROUSEL",
            "children": [{"media_id": cid} for cid in child_ids],
            "caption": text,
            "access_token": self.page_token,
        }
        carousel_result = self._request("POST", carousel_url, data=carousel_data)

        if "error" in carousel_result:
            return PostResult("instagram", False,
                              error=carousel_result["error"].get("message", str(carousel_result["error"])))

        container_id = carousel_result.get("id", "")

        if not self._wait_for_container(container_id):
            return PostResult("instagram", False, error="Carousel container status check failed")

        return self._publish_container(container_id)

    def post_video(self, text: str, video_path: str,
                   thumbnail_path: Optional[str] = None) -> PostResult:
        # Create video container
        url = self._api_url(f"{self.account_id}/media")
        data = {
            "media_type": "VIDEO",
            "video_url": video_path if video_path.startswith("http") else f"file://{os.path.abspath(video_path)}",
            "caption": text,
            "access_token": self.page_token,
        }
        if thumbnail_path:
            data["thumb_offset"] = "0"  # Use first frame
            # Or use custom thumbnail URL

        result = self._request("POST", url, data=data)

        if "error" in result:
            return PostResult("instagram", False,
                              error=result["error"].get("message", str(result["error"])))

        container_id = result.get("id", "")

        # Videos take longer to process
        if not self._wait_for_container(container_id, max_retries=15, delay=10):
            return PostResult("instagram", False,
                              error="Video container status check failed or timed out")

        return self._publish_container(container_id)

    def _wait_for_container(self, container_id: str, max_retries: int = 8,
                            delay: int = 5) -> bool:
        """Poll container status until ready or error."""
        url = self._api_url(f"{container_id}")
        params = {
            "fields": "status_code",
            "access_token": self.page_token,
        }

        for i in range(max_retries):
            full_url = f"{url}?{urlencode(params)}"
            result = self._request("GET", full_url)
            status = result.get("status_code", "")
            if status == "FINISHED":
                return True
            elif status in ("ERROR", "EXPIRED"):
                return False
            time.sleep(delay)

        return False  # Timed out

    def _publish_container(self, container_id: str) -> PostResult:
        url = self._api_url(f"{self.account_id}/media_publish")
        data = {
            "creation_id": container_id,
            "access_token": self.page_token,
        }
        result = self._request("POST", url, data=data)

        if "error" in result:
            return PostResult("instagram", False,
                              error=result["error"].get("message", str(result["error"])))

        media_id = result.get("id", "")
        return PostResult("instagram", True, post_id=media_id,
                          url=f"https://instagram.com/p/{media_id}")

    def validate_config(self) -> List[str]:
        errors = []
        if not self.account_id:
            errors.append("Instagram: business_account_id is required")
        if not self.page_token:
            errors.append("Instagram: page_access_token is required")
        return errors