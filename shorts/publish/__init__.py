"""Capa de publicación (FASE 2): YouTube Data API v3 con OAuth 2.0 real."""
from .base import (
    Publisher, PublishConfigError, PublishError, PublishMetadata, PublishResult,
    PublishTransientError, PublishingNotConfigured,
)
from .http import HttpResponse, NetworkError, UrllibTransport
from .metadata import (
    ALLOWED_VISIBILITIES, CATEGORY_ID, build_publish_metadata, build_youtube_title,
    load_run_context, metadata_to_api_body, normalize_publish_at, shorts_url, video_url, watch_url,
)
from .registry import PublishedRegistry
from .service import publish_video
from .youtube import (
    OAUTH_TOKEN_URL, REQUIRED_ENV_VARS, YOUTUBE_API_URL, YOUTUBE_READONLY_SCOPE, YOUTUBE_THUMBNAIL_URL,
    YOUTUBE_UPLOAD_SCOPE, YOUTUBE_UPLOAD_URL, OAuthTokenError, RetryPolicy, UploadSessionExpired,
    YouTubeApi, YouTubeApiError, YouTubePublisher, sha256_file,
)

__all__ = [
    "Publisher", "PublishConfigError", "PublishError", "PublishMetadata", "PublishResult",
    "PublishTransientError", "PublishingNotConfigured",
    "HttpResponse", "NetworkError", "UrllibTransport",
    "ALLOWED_VISIBILITIES", "CATEGORY_ID", "build_publish_metadata", "build_youtube_title",
    "load_run_context", "metadata_to_api_body", "normalize_publish_at", "shorts_url", "watch_url", "video_url",
    "PublishedRegistry", "publish_video",
    "OAUTH_TOKEN_URL", "REQUIRED_ENV_VARS", "YOUTUBE_API_URL", "YOUTUBE_READONLY_SCOPE", "YOUTUBE_THUMBNAIL_URL",
    "YOUTUBE_UPLOAD_SCOPE", "YOUTUBE_UPLOAD_URL", "OAuthTokenError", "RetryPolicy", "UploadSessionExpired",
    "YouTubeApi", "YouTubeApiError", "YouTubePublisher", "sha256_file",
]
