#!/usr/bin/env python3
"""Static contracts for the dingyivac.com production-domain cutover."""

from __future__ import annotations

import re
import struct
import unittest
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from html.parser import HTMLParser
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ICP_NUMBER = "京ICP备2026049830号-1"
PSB_NUMBER = "京公网安备11010802049956号"
PSB_QUERY_URL = "https://beian.mps.gov.cn/#/query/webSearch?code=11010802049956"
PSB_BADGE_PATH = "assets/brand/mps-beian.png"
PRODUCTION_ORIGIN = "https://dingyivac.com"
CONTENT_PAGES = {
    "index.html": f"{PRODUCTION_ORIGIN}/",
    "about.html": f"{PRODUCTION_ORIGIN}/about.html",
    "business.html": f"{PRODUCTION_ORIGIN}/business.html",
    "brands.html": f"{PRODUCTION_ORIGIN}/brands.html",
    "cases.html": f"{PRODUCTION_ORIGIN}/cases.html",
    "contact.html": f"{PRODUCTION_ORIGIN}/contact.html",
}
ALL_PAGES = (*CONTENT_PAGES, "404.html")


class HtmlContractParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.elements: list[tuple[str, dict[str, str | None]]] = []
        self._icp_link_depth = 0
        self.icp_link_text: list[str] = []

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        attributes = dict(attrs)
        self.elements.append((tag, attributes))
        if tag == "a" and attributes.get("data-config") == "icp":
            self._icp_link_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._icp_link_depth:
            self._icp_link_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._icp_link_depth and data.strip():
            self.icp_link_text.append(data.strip())

    def find(self, tag: str, **attrs: str) -> list[dict[str, str | None]]:
        return [
            attributes
            for element_tag, attributes in self.elements
            if element_tag == tag
            and all(attributes.get(key) == value for key, value in attrs.items())
        ]


def parse_html(filename: str) -> HtmlContractParser:
    parser = HtmlContractParser()
    parser.feed((ROOT / filename).read_text(encoding="utf-8"))
    return parser


VOID_ELEMENTS = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
)


class Node:
    """Minimal element tree node so footer tests can assert nesting and order."""

    def __init__(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tag = tag
        self.attrs = dict(attrs)
        self.children: list[Node | str] = []

    @property
    def classes(self) -> set[str]:
        return set((self.attrs.get("class") or "").split())

    @property
    def element_children(self) -> list[Node]:
        return [child for child in self.children if isinstance(child, Node)]

    def iter(self) -> Iterator[Node]:
        for child in self.element_children:
            yield child
            yield from child.iter()

    def text(self) -> str:
        return "".join(
            child if isinstance(child, str) else child.text() for child in self.children
        )


class TreeParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("#document", [])
        self._stack = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = Node(tag, attrs)
        self._stack[-1].children.append(node)
        if tag not in VOID_ELEMENTS:
            self._stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._stack[-1].children.append(Node(tag, attrs))

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self._stack) - 1, 0, -1):
            if self._stack[index].tag == tag:
                del self._stack[index:]
                return

    def handle_data(self, data: str) -> None:
        self._stack[-1].children.append(data)


def parse_tree(filename: str) -> Node:
    parser = TreeParser()
    parser.feed((ROOT / filename).read_text(encoding="utf-8"))
    parser.close()
    return parser.root


def footer_psb_link(document: Node) -> Node:
    links = [node for node in document.iter() if node.tag == "a" and "footer-psb" in node.classes]
    if len(links) != 1:
        raise AssertionError(f"expected exactly one footer PSB link, found {len(links)}")
    return links[0]


def css_rule(source: str, selector: str) -> dict[str, str]:
    match = re.search(r"(?:^|[}\s])" + re.escape(selector) + r"\s*\{([^}]*)\}", source)
    if not match:
        return {}
    declarations: dict[str, str] = {}
    for declaration in match.group(1).split(";"):
        if ":" in declaration:
            name, value = declaration.split(":", 1)
            declarations[name.strip()] = value.strip()
    return declarations


class DomainCutoverContractTest(unittest.TestCase):
    def test_all_seven_pages_declare_the_official_brand_favicon(self) -> None:
        for filename in ALL_PAGES:
            page = parse_html(filename)
            icon_links = [
                attributes
                for tag, attributes in page.elements
                if tag == "link"
                and "icon" in (attributes.get("rel") or "").split()
            ]
            with self.subTest(page=filename):
                self.assertEqual(1, len(icon_links))
                self.assertEqual("icon", icon_links[0].get("rel"))
                icon_path = "assets/brand/dingyi-favicon.ico?v=20261031"
                expected_href = f"{PRODUCTION_ORIGIN}/{icon_path}" if filename == "404.html" else icon_path
                self.assertEqual(expected_href, icon_links[0].get("href"))
                self.assertEqual("image/x-icon", icon_links[0].get("type"))
                self.assertEqual("16x16 32x32 48x48 64x64", icon_links[0].get("sizes"))
                self.assertFalse(page.find("link", rel="apple-touch-icon"))

    def test_site_config_contains_the_approved_icp_number(self) -> None:
        source = (ROOT / "js/site-config.js").read_text(encoding="utf-8")
        match = re.search(r"\bicp\s*:\s*([\"'])(.*?)\1", source)
        self.assertIsNotNone(match, "site config must declare the ICP field")
        self.assertEqual(ICP_NUMBER, match.group(2))

    def test_each_content_page_has_one_canonical_and_open_graph_url(self) -> None:
        for filename, expected_url in CONTENT_PAGES.items():
            page = parse_html(filename)
            canonicals = page.find("link", rel="canonical")
            open_graph_urls = page.find("meta", property="og:url")
            with self.subTest(page=filename):
                self.assertEqual([expected_url], [item.get("href") for item in canonicals])
                self.assertEqual(
                    [expected_url], [item.get("content") for item in open_graph_urls]
                )

    def test_all_seven_footers_have_a_linked_static_icp_fallback(self) -> None:
        for filename in ALL_PAGES:
            page = parse_html(filename)
            links = page.find(
                "a",
                **{
                    "data-config": "icp",
                    "href": "https://beian.miit.gov.cn/",
                },
            )
            with self.subTest(page=filename):
                self.assertEqual(1, len(links))
                self.assertEqual([ICP_NUMBER], page.icp_link_text)

    def test_site_config_declares_the_psb_filing_number_and_query_url(self) -> None:
        source = (ROOT / "js/site-config.js").read_text(encoding="utf-8")
        for key, expected in (("psb", PSB_NUMBER), ("psbUrl", PSB_QUERY_URL)):
            match = re.search(rf"\b{key}\s*:\s*([\"'])(.*?)\1", source)
            with self.subTest(key=key):
                self.assertIsNotNone(match, f"site config must declare {key}")
                self.assertEqual(expected, match.group(2))

    def test_psb_badge_is_a_small_local_png(self) -> None:
        data = (ROOT / PSB_BADGE_PATH).read_bytes()
        self.assertEqual(b"\x89PNG\r\n\x1a\n", data[:8])
        self.assertEqual(b"IHDR", data[12:16])
        self.assertEqual((62, 67), struct.unpack(">II", data[16:24]))
        self.assertLess(len(data), 16 * 1024)

    def test_all_seven_footers_group_icp_then_psb_filing_links(self) -> None:
        for filename in ALL_PAGES:
            document = parse_tree(filename)
            bottoms = [
                node for node in document.iter()
                if node.tag == "div" and {"footer-bottom", "container"} <= node.classes
            ]
            with self.subTest(page=filename):
                self.assertEqual(1, len(bottoms))
                groups = [node for node in bottoms[0].element_children if "footer-filings" in node.classes]
                self.assertEqual(1, len(groups))
                links = groups[0].element_children
                self.assertEqual(["a", "a"], [link.tag for link in links])
                self.assertEqual("icp", links[0].attrs.get("data-config"))
                self.assertIs(footer_psb_link(document), links[1])

    def test_all_seven_psb_links_show_badge_then_hydratable_text(self) -> None:
        for filename in ALL_PAGES:
            link = footer_psb_link(parse_tree(filename))
            badge, label = link.element_children[0], link.element_children[-1]
            with self.subTest(page=filename):
                self.assertEqual(PSB_QUERY_URL, link.attrs.get("href"))
                self.assertEqual("psbUrl", link.attrs.get("data-config-href"))
                self.assertEqual("_blank", link.attrs.get("target"))
                self.assertLessEqual({"noopener", "noreferrer"}, set((link.attrs.get("rel") or "").split()))
                self.assertNotIn("data-config", link.attrs, "hydrating the link text would remove the badge")
                self.assertEqual(PSB_NUMBER, link.text().strip())

                self.assertEqual("img", badge.tag, "the badge must sit to the left of the text")
                self.assertEqual("", badge.attrs.get("alt"))
                self.assertEqual(("16", "16"), (badge.attrs.get("width"), badge.attrs.get("height")))

                self.assertEqual("span", label.tag)
                self.assertEqual("psb", label.attrs.get("data-config"))
                self.assertEqual([], label.element_children)
                self.assertEqual(PSB_NUMBER, label.text())

    def test_psb_badge_paths_follow_each_page_mount_convention(self) -> None:
        for filename in CONTENT_PAGES:
            link = footer_psb_link(parse_tree(filename))
            with self.subTest(page=filename):
                self.assertEqual(["img", "span"], [node.tag for node in link.element_children])
                self.assertEqual(PSB_BADGE_PATH, link.element_children[0].attrs.get("src"))

        link = footer_psb_link(parse_tree("404.html"))
        self.assertEqual(["img", "noscript", "span"], [node.tag for node in link.element_children])
        badge, fallback = link.element_children[:2]
        self.assertIsNone(badge.attrs.get("src"), "deep 404 paths must not resolve a relative badge")
        self.assertEqual(PSB_BADGE_PATH, badge.attrs.get("data-site-image"))
        self.assertEqual(["img"], [node.tag for node in fallback.element_children])
        self.assertEqual(f"{PRODUCTION_ORIGIN}/{PSB_BADGE_PATH}", fallback.element_children[0].attrs.get("src"))
        self.assertEqual("", fallback.element_children[0].attrs.get("alt"))

    def test_footer_filing_styles_keep_badge_crisp_and_links_wrapping(self) -> None:
        css = (ROOT / "css/style.css").read_text(encoding="utf-8")
        filings = css_rule(css, ".footer-filings")
        badge = css_rule(css, ".footer-psb img")
        self.assertEqual("flex", filings.get("display"))
        self.assertEqual("wrap", filings.get("flex-wrap"))
        self.assertEqual("nowrap", css_rule(css, ".footer-filings a").get("white-space"))
        self.assertEqual("center", css_rule(css, ".footer-psb").get("align-items"))
        self.assertEqual(
            {"width": "16px", "height": "16px", "flex": "none", "object-fit": "contain"},
            {key: badge.get(key) for key in ("width", "height", "flex", "object-fit")},
        )
        # 404 的 data-site-image 徽标在脚本补 src 前隐藏，无 JS 时改由 noscript 绝对地址图标显示。
        self.assertEqual("none", css_rule(css, "img[data-site-image]:not([src])").get("display"))

    def test_robots_and_sitemap_publish_only_production_urls(self) -> None:
        robots = (ROOT / "robots.txt").read_text(encoding="utf-8")
        self.assertIn(f"Sitemap: {PRODUCTION_ORIGIN}/sitemap.xml", robots)
        self.assertNotIn("zdywrnm.github.io", robots)
        self.assertNotIn("启用正式域名后", robots)

        root = ET.parse(ROOT / "sitemap.xml").getroot()
        namespace = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locations = [element.text for element in root.findall("sm:url/sm:loc", namespace)]
        self.assertEqual(list(CONTENT_PAGES.values()), locations)

    def test_404_keeps_pages_mount_adaptation_with_production_no_js_fallbacks(self) -> None:
        page = parse_html("404.html")
        source = (ROOT / "404.html").read_text(encoding="utf-8")

        fallback_links = [
            attributes
            for attributes in page.find("a")
            if attributes.get("data-site-path") is not None
        ]
        self.assertGreater(len(fallback_links), 10)
        for link in fallback_links:
            with self.subTest(path=link.get("data-site-path")):
                self.assertTrue(
                    (link.get("href") or "").startswith(f"{PRODUCTION_ORIGIN}/")
                )

        styles = page.find("link", rel="stylesheet")
        self.assertEqual(1, len(styles))
        self.assertTrue((styles[0].get("href") or "").startswith(PRODUCTION_ORIGIN))
        self.assertEqual("css/style.css?v=20261217-psb1", styles[0].get("data-site-path"))
        self.assertIn('var projectRoot = "/dykj-web/"', source)
        self.assertIn("github\\.io", source)
        self.assertIn("window.__DINGYI_SITE_ROOT__", source)

    def test_cutover_placeholders_and_outdated_handover_copy_are_removed(self) -> None:
        index = (ROOT / "index.html").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        handover = (ROOT / "docs/DEPLOY-HANDOVER.md").read_text(encoding="utf-8")

        self.assertNotIn("备案和正式域名启用后再补充 canonical", index)
        self.assertIn(ICP_NUMBER, readme)
        self.assertNotIn("icp` 字段替换为真实备案号", readme)
        self.assertIn(ICP_NUMBER, handover)
        self.assertNotIn("`icp`（备案号，当前为空字符串）", handover)
        self.assertNotIn("`icp` 填入真实备案号", handover)

    def test_github_pages_preview_uses_the_current_repository_owner(self) -> None:
        current_preview = "https://yrjmdqmmx.github.io/dykj-web/"
        retired_owner = "zdywrnm"
        checked_files = (
            "README.md",
            "docs/DEPLOY-HANDOVER.md",
            "tests/home_ui_contract_test.py",
            "tests/map_runtime_test.js",
            "tests/e2e/navigation-map.spec.js",
        )

        self.assertIn(current_preview, (ROOT / "README.md").read_text(encoding="utf-8"))
        for filename in checked_files:
            with self.subTest(file=filename):
                source = (ROOT / filename).read_text(encoding="utf-8")
                self.assertNotIn(retired_owner, source)

    def test_ecs_deploy_verifies_the_canonical_https_host(self) -> None:
        workflow = (ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8")
        self.assertIn("--exclude='.well-known/acme-challenge/'", workflow)
        self.assertIn('https://dingyivac.com/index.html', workflow)
        self.assertIn('--resolve "dingyivac.com:443:${{ secrets.SERVER_HOST }}"', workflow)
        self.assertNotIn('http://${{ secrets.SERVER_HOST }}/index.html', workflow)


if __name__ == "__main__":
    unittest.main(verbosity=2)
