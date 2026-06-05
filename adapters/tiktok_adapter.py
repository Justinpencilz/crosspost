"""Adapter for TikTok Content Posting API."""

import json
import os
import time
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

import urllib.request
import urllib.error

from . import BaseAdapter, PostResult


class TikTokAdapter(BaseAdapter):
    """Post to TikTok via the TikTok Content Posting API.

    Docs: https://developers.tiktok.com/documentation/content-posting

    Flow: Initialize → Upload → Complete → Post
    """

    name = "tiktok"
    API = "https://open.tiktokapis.com/v2"

    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.open_id = config.get("open_id", "")
        self.access_token = config.get("access_token", "")

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json; charset=UTF-8",
        }

    def _request(self, method: str, url: str, data: Optional[Any] = None,
                 headers: Optional[Dict] = None) -> Dict:
        """Make a JSON API request."""
        try:
            if headers is None:
                headers = self._headers()

            body = None
            if data is not None:
                body = json.dumps(data).encode()

            req = urllib.request.Request(
                url, data=body, headers=headers, method=method
            )

            with urllib.request.urlopen(req, timeout=120) as resp:
                return json.loads(resp.read().decode())

        except urllib.error.HTTPError as e:
            try:
                err_body = json.loads(e.read().decode())
                msg = err_body.get("error", {}).get("message", str(err_body))
            except Exception:
                msg = str(e)
            return {"error": {"code": e.code, "message": msg}}
        except Exception as e:
            return {"error": {"message": str(e)}}

    def post_text(self, text: str) -> PostResult:
        # TikTok requires video for content posts
        return PostResult("tiktok", False,
                          error="TikTok Content Posting API requires video. Use post_video().")

    def post_image(self, text: str, image_paths: List[str]) -> PostResult:
        # TikTok supports image posts (photo mode) but via video-container.
        # For simplicity, skip this for now.
        return PostResult("tiktok", False,
                          error="TikTok image posting not yet supported via this adapter. Use post_video().")

    def post_video(self, text: str, video_path: str,
                   thumbnail_path: Optional[str] = None) -> PostResult:
        """Post a video to TikTok."""
        # Check file size
        file_size = os.path.getsize(video_path)

        # Step 1: Initialize upload
        init_url = f"{self.API}/video/upload/init/"
        init_data = {
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": file_size,
                "chunk_size": max(file_size // 10, 1024 * 1024),  # ~10 chunks, min 1MB
            },
            "access_token": self.access_token,
            "open_id": self.open_id,
        }
        init_result = self._request("POST", init_url, data=init_data)

        if "error" in init_result:
            return PostResult("tiktok", False,
                              error=f"Init upload failed: {init_result['error'].get('message', str(init_result['error']))}")

        upload_url = init_result.get("data", {}).get("upload_url")
        publish_id = init_result.get("data", {}).get("publish_id")

        if not upload_url:
            return PostResult("tiktok", False, error="No upload URL returned from init")

        # Step 2: Upload video file (single chunk for simplicity)
        # For large files, implement chunked upload
        with open(video_path, "rb") as f:
            video_data = f.read()

        try:
            upload_req = urllib.request.Request(
                upload_url,
                data=video_data,
                headers={
                    "Content-Type": "video/mp4",
                    "Content-Length": str(file_size),
                },
                method="POST",
            )
            with urllib.request.urlopen(upload_req, timeout=300) as resp:
                upload_result = json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            try:
                err_body = json.loads(e.read().decode())
            except Exception:
                err_body = {"message": str(e)}
            return PostResult("tiktok", False,
                              error=f"Upload failed: {err_body.get('message', str(e))}")
        except Exception as e:
            return PostResult("tiktok", False,
                              error=f"Upload failed: {e}")

        if "error" in upload_result:
            return PostResult("tiktok", False,
                              error=f"Upload failed: {upload_result.get('error', {})}")

        # Step 3: Complete upload
        complete_url = f"{self.API}/video/upload/complete/"
        complete_data = {
            "publish_id": publish_id,
            "access_token": self.access_token,
            "open_id": self.open_id,
        }
        complete_result = self._request("POST", complete_url, data=complete_data)

        if "error" in complete_result:
            return PostResult("tiktok", False,
                              error=f"Complete upload failed: {complete_result['error'].get('message', str(complete_result['error']))}")

        # Step 4: Create the post
        post_url = f"{self.API}/video/publish/"
        post_data = {
            "post_info": {
                "privacy_level": "PUBLIC_TO_EVERYONE",
                "title": text,
                "disable_duet": False,
                "disable_stitch": False,
                "disable_comment": False,
            },
            "source_info": {
                "publish_id": publish_id,
            },
            "access_token": self.access_token,
            "open_id": self.open_id,
        }
        post_result = self._request("POST", post_url, data=post_data)

        if "error" in post_result:
            return PostResult("tiktok", False,
                              error=f"Post creation failed: {post_result['error'].get('message', str(post_result['error']))}")

        # TikTok returns status URL for checking publish status
        status_check_url = post_result.get("data", {}).get("status_code_url", "")
        return PostResult("tiktok", True,
                          data={
                              "publish_id": publish_id,
                              "status_check_url": status_check_url,
                          })

    def validate_config(self) -> List[str]:
        errors = []
        if not self.open_id:
            errors.append("TikTok: open_id is required")
        if not self.access_token:
            errors.append("TikTok: access_token is required")
        return errors