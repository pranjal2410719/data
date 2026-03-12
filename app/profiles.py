from dataclasses import dataclass, field


@dataclass(frozen=True)
class SourceProfile:
    item_selector: str
    title_selectors: list[str] = field(default_factory=list)
    description_selectors: list[str] = field(default_factory=list)
    primary_url_selectors: list[str] = field(default_factory=list)
    image_selectors: list[str] = field(default_factory=list)
    next_page_selectors: list[str] = field(default_factory=list)
    denied_image_patterns: list[str] = field(default_factory=list)
    resolve_campaign_url: bool = False
    pagination_mode: str = "link"


DEFAULT_IMAGE_DENY_PATTERNS = [
    ".svg",
    "sprite",
    "icon",
    "favicon",
    "logo-placeholder",
    "default-avatar",
]


SOURCE_PROFILES: dict[str, SourceProfile] = {
    "mygov_campaigns": SourceProfile(
        item_selector=".view-content > .views-row",
        title_selectors=[
            ".campaign_img img[title]",
            ".campaign_img img[alt]",
            ".description p",
        ],
        description_selectors=[
            ".description",
            ".field-name-body",
            "p",
        ],
        primary_url_selectors=[
            ".view_campaign a[href]",
        ],
        image_selectors=[
            ".campaign_img img",
        ],
        next_page_selectors=[
            ".pager-load-more a[href]",
        ],
        denied_image_patterns=DEFAULT_IMAGE_DENY_PATTERNS,
        resolve_campaign_url=True,
        pagination_mode="drupal_views_ajax",
    ),
    "generic_campaigns": SourceProfile(
        item_selector="article, .campaign, .campaign-card, .card",
        title_selectors=[
            "h1",
            "h2",
            "h3",
            "h4",
            "[title]",
            "img[alt]",
            "a[title]",
        ],
        description_selectors=[
            ".description",
            ".summary",
            ".excerpt",
            "p",
        ],
        primary_url_selectors=[
            "a[href]",
        ],
        image_selectors=[
            "img",
        ],
        next_page_selectors=[
            ".pager-load-more a[href]",
        ],
        denied_image_patterns=DEFAULT_IMAGE_DENY_PATTERNS,
        resolve_campaign_url=False,
        pagination_mode="link",
    ),
}
