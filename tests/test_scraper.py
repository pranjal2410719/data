import json

import httpx
import pytest

from app.scraper import ScraperService


@pytest.mark.asyncio
async def test_scrape_all_extracts_campaign_shapes(tmp_path):
    sources_path = tmp_path / "sources.json"
    sources_path.write_text(
        json.dumps(
            {
                "sources": [
                    {
                        "name": "Example",
                        "url": "https://example.com",
                        "profile": "generic_campaigns",
                        "limit": 2,
                        "max_pages": 1,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    service = ScraperService(sources_path, timeout_seconds=5)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            text="""
            <html>
              <body>
                <article>
                  <h2>First Campaign</h2>
                  <p>First description</p>
                  <a href="/campaigns/first">Read more</a>
                  <img src="/images/first.jpg" />
                  <img src="/images/logo.svg" />
                </article>
                <article>
                  <h2>Second Campaign</h2>
                  <p>Second description</p>
                  <a href="/campaigns/second">Read more</a>
                  <img src="/images/second.jpg" />
                </article>
                <article>
                  <h2>Third Campaign</h2>
                  <p>Third description</p>
                </article>
              </body>
            </html>
            """,
        )

    transport = httpx.MockTransport(handler)

    original_client = httpx.AsyncClient

    class PatchedAsyncClient(httpx.AsyncClient):
        def __init__(self, *args, **kwargs):
            kwargs["transport"] = transport
            super().__init__(*args, **kwargs)

    httpx.AsyncClient = PatchedAsyncClient
    try:
        snapshot = await service.scrape_all()
    finally:
        httpx.AsyncClient = original_client

    assert snapshot.status == "success"
    assert snapshot.records[0].items[0].text.title == "First Campaign"
    assert snapshot.records[0].items[0].text.description == "First description"
    assert snapshot.records[0].items[0].urls.direct_url == "https://example.com/campaigns/first"
    assert snapshot.records[0].items[0].images.thumbnail_url == "https://example.com/images/first.jpg"
    assert snapshot.records[0].items[0].images.image_urls == ["https://example.com/images/first.jpg"]
    assert snapshot.records[0].items[1].text.title == "Second Campaign"


@pytest.mark.asyncio
async def test_scrape_all_follows_load_more_pages(tmp_path):
    sources_path = tmp_path / "sources.json"
    sources_path.write_text(
        json.dumps(
            {
                "sources": [
                    {
                        "name": "MyGov",
                        "url": "https://example.com/campaigns",
                        "profile": "generic_campaigns",
                        "limit": 3,
                        "max_pages": 3,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    service = ScraperService(sources_path, timeout_seconds=5)

    pages = {
        "https://example.com/campaigns": """
            <article>
              <img src="/img/one.jpg" alt="One" />
              <p>First page item</p>
              <a href="/campaigns/one">View</a>
            </article>
            <div class="item-list"><ul class="pager pager-load-more"><li><a href="/campaigns?page=1">+More Campaigns</a></li></ul></div>
        """,
        "https://example.com/campaigns?page=1": """
            <article>
              <img src="/img/two.jpg" alt="Two" />
              <p>Second page item</p>
              <a href="/campaigns/two">View</a>
            </article>
            <article>
              <img src="/img/three.jpg" alt="Three" />
              <p>Third page item</p>
              <a href="/campaigns/three">View</a>
            </article>
        """,
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=pages[str(request.url)])

    transport = httpx.MockTransport(handler)
    original_client = httpx.AsyncClient

    class PatchedAsyncClient(httpx.AsyncClient):
        def __init__(self, *args, **kwargs):
            kwargs["transport"] = transport
            super().__init__(*args, **kwargs)

    httpx.AsyncClient = PatchedAsyncClient
    try:
        snapshot = await service.scrape_all()
    finally:
        httpx.AsyncClient = original_client

    titles = [item.text.title for item in snapshot.records[0].items]
    assert titles == ["One", "Two", "Three"]


@pytest.mark.asyncio
async def test_mygov_scrape_uses_views_ajax_load_more(tmp_path):
    sources_path = tmp_path / "sources.json"
    sources_path.write_text(
        json.dumps(
            {
                "sources": [
                    {
                        "name": "MyGov",
                        "url": "https://www.mygov.in/campaigns/",
                        "profile": "mygov_campaigns",
                        "limit": 4,
                        "max_pages": 2,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    service = ScraperService(sources_path, timeout_seconds=5)

    first_page = """
        <div class="view view-campaign-view view-id-campaign_view view-display-id-page view-dom-id-dom123">
          <div class="view-content">
            <div class="views-row">
              <div class="campaign_img"><img src="/img/one.jpg" alt="One" /></div>
              <div class="description"><p>First page item</p></div>
              <div class="view_campaign"><a href="/campaigns/one">View</a></div>
            </div>
            <div class="views-row">
              <div class="campaign_img"><img src="/img/two.jpg" alt="Two" /></div>
              <div class="description"><p>Second page item</p></div>
              <div class="view_campaign"><a href="/campaigns/two">View</a></div>
            </div>
          </div>
          <div class="item-list"><ul class="pager pager-load-more"><li><a href="/campaigns/?page=1">+More Campaigns</a></li></ul></div>
        </div>
        <script>
        jQuery.extend(Drupal.settings, {"views":{"ajax_path":"\\/views\\/ajax\\/","ajaxViews":{"views_dom_id:dom123":{"view_name":"campaign_view","view_display_id":"page","view_dom_id":"dom123","pager_element":0}}}});
        </script>
    """
    ajax_page = json.dumps(
        [
            {"command": "settings", "settings": {}, "merge": True},
            {
                "command": "viewsLoadMoreAppend",
                "data": """
                    <div class="view-content">
                      <div class="views-row">
                        <div class="campaign_img"><img src="/img/three.jpg" alt="Three" /></div>
                        <div class="description"><p>Third page item</p></div>
                        <div class="view_campaign"><a href="/campaigns/three">View</a></div>
                      </div>
                      <div class="views-row">
                        <div class="campaign_img"><img src="/img/four.jpg" alt="Four" /></div>
                        <div class="description"><p>Fourth page item</p></div>
                        <div class="view_campaign"><a href="/campaigns/four">View</a></div>
                      </div>
                    </div>
                """,
            },
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://www.mygov.in/campaigns/":
            return httpx.Response(200, text=first_page)
        if request.url.path == "/views/ajax/" and request.url.params.get("page") == "1":
            return httpx.Response(200, text=ajax_page)
        return httpx.Response(404, text="not found")

    transport = httpx.MockTransport(handler)
    original_client = httpx.AsyncClient

    class PatchedAsyncClient(httpx.AsyncClient):
        def __init__(self, *args, **kwargs):
            kwargs["transport"] = transport
            super().__init__(*args, **kwargs)

    httpx.AsyncClient = PatchedAsyncClient
    try:
        snapshot = await service.scrape_all()
    finally:
        httpx.AsyncClient = original_client

    titles = [item.text.title for item in snapshot.records[0].items]
    assert titles == ["One", "Two", "Three", "Four"]
