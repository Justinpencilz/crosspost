"""Adapter for X/Twitter via the xurl CLI."""

import json
import subprocess
from typing import Any, Dict, List, Optional

from . import BaseAdapter, PostResult


class XAdapter(BaseAdapter):
    """Post to X/Twitter using xurl CLI."""

    name = "x"

    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.app_name = config.get("app_name", "crosspost")
        self.username = config.get("username", "")

    def _run_xurl(self, *args: str) -> Dict:
        """Run xurl command and return parsed JSON."""
        cmd = ["xurl", "--app", self.app_name] + list(args)
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            if result.returncode != 0:
                # Try to parse error from stdout (xurl returns errors there)
                try:
                    return json.loads(result.stdout)
                except json.JSONDecodeError:
                    return {"errors": [{"message": result.stderr or result.stdout}]}
            return json.loads(result.stdout) if result.stdout else {"data": {}}
        except FileNotFoundError:
            return {"errors": [{"message": "xurl CLI not found. Install: curl -fsSL https://raw.githubusercontent.com/xdevplatform/xurl/main/install.sh | bash"}]}
        except subprocess.TimeoutExpired:
            return {"errors": [{"message": "xurl command timed out"}]}
        except json.JSONDecodeError as e:
            return {"errors": [{"message": f"Failed to parse xurl output: {e}"}]}

    def _get_media_id(self, file_path: str) -> Optional[str]:
        """Upload media to X and return media ID."""
        result = self._run_xurl("media", "upload", file_path)
        if "errors" in result:
            return None
        return result.get("data", {}).get("id")

    def post_text(self, text: str) -> PostResult:
        result = self._run_xurl("post", text)

        if "errors" in result:
            err_msg = "; ".join(e.get("message", str(e)) for e in result.get("errors", []))
            return PostResult("x", False, error=err_msg)

        post_id = result.get("data", {}).get("id", "")
        return PostResult("x", True, post_id=post_id,
                          url=f"https://x.com/i/status/{post_id}")

    def post_image(self, text: str, image_paths: List[str]) -> PostResult:
        # Upload all images
        media_ids = []
        for path in image_paths:
            mid = self._get_media_id(path)
            if mid:
                media_ids.append(mid)

        if not media_ids:
            return PostResult("x", False, error="Failed to upload any images")

        # Build command with all media IDs
        cmd = ["post", text]
        for mid in media_ids:
            cmd.extend(["--media-id", mid])

        result = self._run_xurl(*cmd)

        if "errors" in result:
            err_msg = "; ".join(e.get("message", str(e)) for e in result.get("errors", []))
            return PostResult("x", False, error=err_msg)

        post_id = result.get("data", {}).get("id", "")
        return PostResult("x", True, post_id=post_id,
                          url=f"https://x.com/i/status/{post_id}")

    def post_video(self, text: str, video_path: str,
                   thumbnail_path: Optional[str] = None) -> PostResult:
        # Upload video (xurl waits for processing by default)
        media_result = self._run_xurl("media", "upload", "--wait", video_path)

        if "errors" in media_result:
            err_msg = "; ".join(e.get("message", str(e)) for e in media_result.get("errors", []))
            return PostResult("x", False, error=f"Video upload failed: {err_msg}")

        media_id = media_result.get("data", {}).get("id")
        if not media_id:
            return PostResult("x", False, error="No media ID returned after upload")

        # Post with video
        result = self._run_xurl("post", text, "--media-id", media_id)

        if "errors" in result:
            err_msg = "; ".join(e.get("message", str(e)) for e in result.get("errors", []))
            return PostResult("x", False, error=err_msg)

        post_id = result.get("data", {}).get("id", "")
        return PostResult("x", True, post_id=post_id,
                          url=f"https://x.com/i/status/{post_id}")

    def validate_config(self) -> List[str]:
        errors = []
        try:
            result = subprocess.run(["which", "xurl"], capture_output=True, text=True)
            if result.returncode != 0:
                errors.append("xurl CLI not installed. Run: curl -fsSL https://raw.githubusercontent.com/xdevplatform/xurl/main/install.sh | bash")
        except Exception as e:
            errors.append(f"Error checking xurl: {e}")
        return errors