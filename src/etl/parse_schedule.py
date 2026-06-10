"""Parse the published HTML training schedule into structured records.

This is the only place that knows the schedule's *format*. Swap the file read
for an S3 GetObject later and the rest of the pipeline is unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from bs4 import BeautifulSoup, Tag

from src.config import SCHEDULE_HTML_PATH


@dataclass
class ScheduleRow:
    week: str           # "WK 01"
    phase: str          # "Python+DSA"
    topics: str         # "Fundamentals, Arrays, HashMaps, Big-O Analysis"
    deliverable: str    # "Lab 1: Pipeline / Lab 2B: DSA Pathfinding"


@dataclass
class ModuleContent:
    """Rich content extracted from a module card (for RAG knowledge base)."""
    module_num: str        # "01"
    module_name: str       # "Core Python & DSA for AI"
    content_type: str      # "theory" | "chapter" | "lab" | "project"
    title: str             # "Big-O & Algorithmic Complexity"
    body: str              # Full text content
    tags: list[str] = field(default_factory=list)


def load_schedule_html(path: str | None = None) -> str:
    return Path(path or SCHEDULE_HTML_PATH).read_text(encoding="utf-8")


def parse_schedule(html: str | None = None) -> list[ScheduleRow]:
    """Parse the weekly schedule table from the training HTML."""
    if html is None:
        html = load_schedule_html()
    soup = BeautifulSoup(html, "html.parser")

    table = soup.find("table", class_="schedule-table") or soup.find("table")
    if table is None:
        return []

    rows: list[ScheduleRow] = []
    body = table.find("tbody") or table
    for tr in body.find_all("tr"):
        cells = [td.get_text(strip=True) for td in tr.find_all("td")]
        if len(cells) < 3:
            continue
        week = cells[0]            # "WK 01"
        phase = cells[1]           # "Python+DSA"
        topics = cells[2]          # "Fundamentals, Arrays, ..."
        deliverable = cells[3] if len(cells) > 3 else ""
        rows.append(ScheduleRow(week=week, phase=phase, topics=topics, deliverable=deliverable))
    return rows


def _card_text(el: Tag) -> str:
    """Extract readable text from a BeautifulSoup element, collapsing whitespace."""
    return " ".join(el.get_text(separator=" ", strip=True).split())


def parse_module_content(html: str | None = None) -> list[ModuleContent]:
    """Extract rich chapter, lab, and theory content from module cards for RAG."""
    if html is None:
        html = load_schedule_html()
    soup = BeautifulSoup(html, "html.parser")

    docs: list[ModuleContent] = []

    for card in soup.find_all("div", class_="module-card"):
        # Module number and name
        num_el = card.find("div", class_="module-num-big")
        name_el = card.find("div", class_="module-name")
        if not num_el or not name_el:
            continue
        mod_num = num_el.get_text(strip=True)
        mod_name = name_el.get_text(strip=True)
        # Clean up trailing pills like "NEW: DSA GATEWAY"
        for pill in name_el.find_all("span", class_="gap-filler-pill"):
            mod_name = mod_name.replace(pill.get_text(strip=True), "").strip()

        # Extract tags
        tags = [t.get_text(strip=True) for t in card.find_all("span", class_="mtag")]

        # Theory intro
        theory_intro = card.find("div", class_="theory-intro")
        if theory_intro:
            docs.append(ModuleContent(
                module_num=mod_num, module_name=mod_name,
                content_type="theory",
                title=f"Module {mod_num}: {mod_name} — Overview",
                body=_card_text(theory_intro),
                tags=tags,
            ))

        # Chapters
        for ch in card.find_all("div", class_="chapter"):
            ch_title_el = ch.find("div", class_="chapter-title")
            ch_dur_el = ch.find("div", class_="chapter-duration")
            ch_body_el = ch.find("div", class_="chapter-body")
            if not ch_title_el:
                continue
            ch_title = ch_title_el.get_text(strip=True)
            ch_dur = ch_dur_el.get_text(strip=True) if ch_dur_el else ""
            ch_body = _card_text(ch_body_el) if ch_body_el else ""
            docs.append(ModuleContent(
                module_num=mod_num, module_name=mod_name,
                content_type="chapter",
                title=f"Module {mod_num}, {ch_title} ({ch_dur})",
                body=ch_body,
                tags=tags,
            ))

        # Labs and projects
        for lab_title_el in card.find_all("div", class_="lab-section-title"):
            lab_title = lab_title_el.get_text(strip=True)
            # Collect sibling elements until the next lab title
            parts = [lab_title]
            sibling = lab_title_el.next_sibling
            while sibling and not (isinstance(sibling, Tag) and "lab-section-title" in (sibling.get("class") or [])):
                if isinstance(sibling, Tag):
                    parts.append(_card_text(sibling))
                sibling = sibling.next_sibling
            docs.append(ModuleContent(
                module_num=mod_num, module_name=mod_name,
                content_type="lab",
                title=f"Module {mod_num}, {lab_title}",
                body=" ".join(parts),
                tags=tags,
            ))

        # Capstone projects
        for proj in card.find_all("div", class_="project-card"):
            proj_name_el = proj.find("div", class_="project-name")
            proj_body_el = proj.find("div", class_="project-body")
            if not proj_name_el:
                continue
            proj_name = proj_name_el.get_text(strip=True)
            proj_body = _card_text(proj_body_el) if proj_body_el else ""
            docs.append(ModuleContent(
                module_num=mod_num, module_name=mod_name,
                content_type="project",
                title=f"Capstone: {proj_name}",
                body=proj_body,
                tags=tags,
            ))

    return docs
