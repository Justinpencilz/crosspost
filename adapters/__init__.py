"""Base adapter for social media platforms."""

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional


class PostResult:
    """Result from posting to a platform."""

    def __init__(self, platform: str, success: bool, post_id: str = "",
                 url: str = "", error: str = "", data: Optional[Dict] = None):
        self.platform = platform
        self.success = success
        self.post_id = post_id
        self.url = url
        self.error = error
        self.data = data or {}

    def __repr__(self) -> str:
        status = "✅" if self.success else "❌"
        return f"{status} [{self.platform}] {self.post_id or self.error}"

    def to_dict(self) -> Dict:
        return {
            "platform": self.platform,
            "success": self.success,
            "post_id": self.post_id,
            "url": self.url,
            "error": self.error,
        }


class BaseAdapter(ABC):
    """Abstract base class for platform adapters."""

    name: str = ""  # e.g. "x", "facebook", "instagram", "tiktok"

    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.enabled = config.get("enabled", False)

    @abstractmethod
    def post_text(self, text: str) -> PostResult:
        """Post a text-only message."""
        ...

    @abstractmethod
    def post_image(self, text: str, image_paths: List[str]) -> PostResult:
        """Post with one or more images."""
        ...

    @abstractmethod
    def post_video(self, text: str, video_path: str, 
                   thumbnail_path: Optional[str] = None) -> PostResult:
        """Post a video. Some platforms require thumbnails."""
        ...

    def post(self, text: str = "", media_paths: Optional[List[str]] = None,
             media_type: str = "none") -> PostResult:
        """Post text and/or media. Dispatches to the right method."""
        if media_type == "video" and media_paths:
            return self.post_video(text, media_paths[0])
        elif media_type == "image" and media_paths:
            return self.post_image(text, media_paths)
        else:
            return self.post_text(text)

    def validate_config(self) -> List[str]:
        """Return list of missing/invalid config fields. Empty = ready."""
        return []