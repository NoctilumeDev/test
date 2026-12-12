"""Keep both reading paths usable. These checks never execute example commands."""

import re
import shlex
import unittest
from pathlib import Path
from urllib.parse import unquote, urlsplit

from yanji.__main__ import parser


ROOT = Path(__file__).resolve().parents[1]
HOMES = {"zh-CN": ROOT / "README.md", "en": ROOT / "README.en.md"}


def pages(locale):
    return {"home": HOMES[locale], **{
        path.relative_to(ROOT / "docs" / locale).as_posix(): path
        for path in (ROOT / "docs" / locale).rglob("*.md")
    }}


def links(page):
    for target in re.findall(r"\]\(([^)\s]+)\)", page.read_text(encoding="utf-8")):
        url = urlsplit(target)
        if url.path and not url.scheme and not url.netloc:
            yield (page.parent / unquote(url.path)).resolve()


class DocumentationPaths(unittest.TestCase):
    def test_both_languages_reach_each_other_and_their_own_home(self):
        zh, en = pages("zh-CN"), pages("en")
        self.assertEqual(set(zh), set(en))
        for own, other in ((zh, en), (en, zh)):
            for key, page in own.items():
                with self.subTest(page=page):
                    targets = set(links(page))
                    self.assertIn(other[key], targets)
                    if key != "home":
                        self.assertIn(own["home"], targets)
                    for target in targets:
                        self.assertTrue(target.exists(), str(target))

    def test_command_examples_use_the_current_options_and_language(self):
        for locale in HOMES:
            lang = "en" if locale == "en" else "zh"
            cli = parser(lang)
            for page in pages(locale).values():
                for line in page.read_text(encoding="utf-8").splitlines():
                    if not line.startswith("yanji "):
                        continue
                    with self.subTest(page=page, command=line):
                        args = shlex.split(line)[1:]
                        if "--help" not in args:
                            self.assertEqual(cli.parse_args(args).lang, lang)
