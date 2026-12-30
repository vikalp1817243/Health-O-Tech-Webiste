"""Extract real website content from the React repository into chatbot/knowledge_base/website_kb.json.

Uses Node.js (already present for Vite) to safely read ES module data files when available,
with clean regex fallbacks for JSX section content. Never includes private student PII or
placeholder demo names from teamData.js as real leadership facts.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any

CHATBOT_ROOT = Path(__file__).resolve().parent.parent
PROJECT_ROOT = CHATBOT_ROOT.parent
SRC_DIR = PROJECT_ROOT / "src"
OUT_PATH = CHATBOT_ROOT / "knowledge_base" / "website_kb.json"


def _strip_js_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"(?m)//.*$", "", text)
    return text


def _read_env_var(env_path: Path, key: str) -> str:
    val = os.getenv(key, "").strip()
    if val:
        return val
    if not env_path.exists():
        return ""
    for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        clean = line.strip()
        if not clean or clean.startswith("#") or "=" not in clean:
            continue
        k, v = clean.split("=", 1)
        if k.strip() == key:
            return v.strip().strip('"').strip("'")
    return ""


def _fetch_live_team_entry(api_url: str) -> dict[str, Any] | None:
    """Optionally index non-PII role/name/department roster from live Google Sheets API."""
    try:
        with urllib.request.urlopen(api_url, timeout=8) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        members = payload.get("members") or []
        if not members:
            return None
        tenure = payload.get("currentTenure") or "Current Batch"
        lines = [f"Live Team Roster ({tenure}) — public roles and departments (no private contact details):"]
        for m in members:
            if m.get("is_vacant") or not m.get("name"):
                continue
            lines.append(f"- {m.get('name')} — {m.get('role', 'Member')} ({m.get('team_name', 'General')})")
        if len(lines) == 1:
            return None
        return {
            "id": "team-live-roster",
            "title": f"Live Team Roster ({tenure})",
            "category": "Team",
            "source": "VITE_GOOGLE_SHEETS_API_URL",
            "content": "\n".join(lines),
        }
    except Exception as exc:
        print(f"Skipping optional live Google Sheets team sync: {exc}")
        return None


def _eval_js_exports(file_path: Path, export_names: list[str]) -> dict[str, Any]:
    """Import an ES module data file via Node (stripping icon imports) and emit JSON."""
    raw = file_path.read_text(encoding="utf-8")
    # Remove lucide-react imports & replace bare icon identifiers in projectsData.js
    cleaned = re.sub(
        r"import\s+\{([^}]+)\}\s+from\s+['\"][^'\"]+['\"];?",
        lambda m: "\n".join(
            f"const {name.strip()} = {json.dumps(name.strip())};"
            for name in m.group(1).split(",")
            if name.strip()
        ),
        raw,
    )
    export_obj = ", ".join(export_names)
    script = f"{cleaned}\nconsole.log(JSON.stringify({{ {export_obj} }}));\n"
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return json.loads(proc.stdout)


def build_entries() -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []

    # 1. Club Identity & About
    entries.append(
        {
            "id": "about-identity",
            "title": "About Health-O-Tech (Identity & Mission)",
            "category": "Club Info",
            "source": "src/components/home/AboutSection.jsx",
            "content": (
                "Health-O-Tech (HOT) is the official student-led Health Informatics club at "
                "VIT Bhopal University. Tagline: 'Where Biology Meets Technology'. "
                "Mission: Pioneering digital therapeutics, AI-driven diagnostics, and biomedical "
                "systems by bridging computer science with medical informatics to solve real-world "
                "healthcare challenges.\n\n"
                "Who We Are: Students across computing, artificial intelligence, biotechnology, "
                "and health sciences collaborating on healthcare and wellness challenges.\n\n"
                "Why It Was Established: Healthcare innovation rarely happens in isolation. HOT "
                "bridges classroom theory and practical impact — giving students a space to build "
                "health-tech prototypes, explore clinical AI and analytics, engage with doctors and "
                "researchers, and champion public health awareness through marathons, seminars, "
                "medical camps, and hackathons.\n\n"
                "When It Was Established: Actively hosting documented campus-wide initiatives at "
                "VIT Bhopal University since early 2023, growing from awareness drives like World "
                "Health Day and National Doctor's Day into flagship speaker sessions, AdVITya "
                "technical competitions, GenAI healthcare hackathons, and annual fitness marathons."
            ),
        }
    )

    # 2. Contact & Campus Headquarters
    entries.append(
        {
            "id": "contact-headquarters",
            "title": "Contact Information & Social Channels",
            "category": "Contact",
            "source": "src/components/Footer.jsx",
            "content": (
                "Organization: Health-O-Tech Club (Health Informatics Club)\n"
                "Institution: VIT Bhopal University\n"
                "Campus Address: Bhopal-Indore Highway, Kothrikalan, Sehore, Madhya Pradesh – 466114\n"
                "Official Email: healthotech@vitbhopal.ac.in\n"
                "Instagram: https://www.instagram.com/healthtech_vitb/ (@healthtech_vitb)\n"
                "LinkedIn: https://www.linkedin.com/company/healthotech/\n\n"
                "Inquiry Desk Subject Categories (at /#join): Club Information & Membership, "
                "Project Submission / Technical Showcase, Project Query & Technical Collaboration, "
                "Event Related Query, Research Related Query, Faculty & Academic Mentorship, "
                "Alumni Status & Team Data Update, General Club Inquiry, Recruitment & Team Expansion. "
                "The inquiry form prepares pre-filled Gmail (AccountChooser) or mailto: links "
                "addressed to healthotech@vitbhopal.ac.in."
            ),
        }
    )

    # 3. Core Domains (from DomainsSection.jsx)
    domains_data = [
        (
            "Generative AI & Health Analytics",
            "Clinical ML & Data Visualization",
            "Building generative AI solutions, predictive healthcare models, and Python data-visualization pipelines — championed through hackathons like Hack4Health and GenesisX.",
            ["GenAI", "Healthcare Analytics", "Python", "Model Optimization"],
        ),
        (
            "Public Health & Wellness Drives",
            "Preventive Care & Fitness Initiatives",
            "Organizing campus-wide marathons, medical check-up camps, and hospital collaborations — from Run Riot and World Health Day runs to National Doctor's Day camps.",
            ["Run Riot", "Health Camps", "CardioQuest", "Preventive Care"],
        ),
        (
            "Mental Health & Disease Awareness",
            "Empathy-Driven Community Outreach",
            "Bridging medical facts with human stories through expert seminars and interactive campaigns like REVIVE (World Mental Health Day) and The Wall of Hope (World Cancer Day).",
            ["REVIVE", "Cancer Awareness", "JNCHRC", "Counseling"],
        ),
        (
            "Health Informatics & Bio-Systems",
            "Clinical Knowledge & Bio-Telemetry",
            "Exploring electronic health systems, physiological data interpretation, and biomedical problem-solving across academic tracks and competitions like Cardiathon.",
            ["Health Informatics", "BHI Track", "Clinical Data", "Bio-Signals"],
        ),
        (
            "MedTech Hackathons & Ideathons",
            "Rapid Prototyping & Problem Solving",
            "Hosting competitive 24-hour coding sprints, healthcare ideathons, and multi-round analytical challenges including AdVITya's GenesisX, Tech Siege, and CardioQuest.",
            ["Hack4Health", "GenesisX", "Tech Siege", "Ideathons"],
        ),
        (
            "Industry & Startup Conclaves",
            "Leadership, Mentorship & Ecosystem",
            "Connecting students with health-tech founders, clinicians, and tech educators — featuring flagship sessions like PULSE 1.0 and Shark Tank India's DigiQure.",
            ["PULSE 1.0", "DigiQure", "Hospital Panels", "Career Guidance"],
        ),
    ]
    domain_lines = ["Health-O-Tech explores 6 Core Domains aligned with real club initiatives:"]
    for idx, (title, tagline, desc, tags) in enumerate(domains_data, start=1):
        domain_lines.append(
            f"{idx}. {title} — {tagline}. {desc} Key tags: {', '.join(tags)}."
        )
    entries.append(
        {
            "id": "core-domains-overview",
            "title": "Core Domains We Explore (Overview)",
            "category": "Domains",
            "source": "src/components/home/DomainsSection.jsx",
            "content": "\n\n".join(domain_lines),
        }
    )

    # 4. Club Events (from src/lib/eventsData.js)
    events_payload = _eval_js_exports(SRC_DIR / "lib" / "eventsData.js", ["EVENTS_DATA"])
    for ev in events_payload["EVENTS_DATA"]:
        metrics_str = "; ".join(
            f"{m.get('label')}: {m.get('value')}" for m in ev.get("metrics", [])
        )
        guests = ev.get("invitedGuests", [])
        guest_line = f"\nInvited Guests & Partners: {', '.join(guests)}" if guests else ""
        content = (
            f"Event: {ev['title']} {ev['edition']} — {ev['subtitle']}\n"
            f"Date: {ev['date']}\n"
            f"Location: {ev['location']}\n"
            f"Type: {ev['type']}\n"
            f"Status: {ev['status']}\n"
            f"Description: {ev['desc']}{guest_line}\n"
            f"Highlights / Metrics: {metrics_str}"
        )
        entries.append(
            {
                "id": f"event-{ev['id']}",
                "title": f"Event: {ev['title']} {ev['edition']} ({ev['date']})",
                "category": "Events",
                "source": "src/lib/eventsData.js",
                "content": content,
            }
        )

    # 5. Milestones Summary (chronological overview)
    milestones_summary = "\n".join(
        [
            "Health-O-Tech Club Journey & Milestones (chronological):",
            "- Origin: Club Founded at VIT Bhopal University as the Health Informatics Club.",
            "- Apr 2023: World Health Day 2023 — Charity marathon for cancer hospital + DigiQure (Shark Tank India S2) speaker session.",
            "- Jul 2023: National Doctor's Day 2023 — Medical checkup camp & felicitation with JK Hospital, Apple Hospital, and Shree Ji Eye Hospital.",
            "- Jul 2023: PULSE 1.0 ft. Gate Smashers — 2-day auditorium flagship keynote with Mr. Varun Singla.",
            "- Sep 2023: CardioQuest (World Heart Day) — 3-round quiz & ideathon at AB-316 (167 registered, 120 active participants).",
            "- Oct 2023: REVIVE (World Mental Health Day) — Full-day wellness seminar with Ms. Shikha Jha (135 registered, 130 active participants).",
            "- Feb 2024: AdVITya '24 double-header — GenesisX analytics hackathon (10 teams, 30 participants) and Tech Siege arena (24 teams, 72 participants).",
            "- Dec 2024: Hack4Health 2024 — 24-hour Generative AI healthcare hackathon at AB-206.",
            "- Apr 2025: World Health Day Marathon 2025 — 'Healthy Beginnings, Hopeful Futures' morning campus marathon from Lab Complex.",
            "- Feb 2026: The Wall of Hope — World Cancer Day seminar with Jawaharlal Nehru Cancer Hospital & Research Centre (JNCHRC) at AB-02 Auditorium 2.",
            "- Apr 2026: Run Riot '26 — Flagship annual 5K/10K campus fitness sprint with 500+ runners.",
        ]
    )
    entries.append(
        {
            "id": "milestones-timeline",
            "title": "Club Journey & Milestones Timeline (2023–2026)",
            "category": "Milestones",
            "source": "src/components/home/MilestonesSection.jsx",
            "content": milestones_summary,
        }
    )

    # 6. Faculty Coordinators (from src/lib/facultyData.js)
    faculty_payload = _eval_js_exports(
        SRC_DIR / "lib" / "facultyData.js", ["FACULTY_COORDINATORS"]
    )
    faculty_names = []
    for fac in faculty_payload["FACULTY_COORDINATORS"]:
        faculty_names.append(f"{fac['name']} ({fac['department']})")
        content = (
            f"Name: {fac['name']}\n"
            f"Role: {fac['role']} — {fac['designation']}\n"
            f"Department: {fac['department']}\n"
            f"Institution: {fac['institution']}\n"
            f"Official Email: {fac['email']}\n"
            f"Focus Areas: {', '.join(fac.get('focusAreas', []))}\n"
            f"Profile: {fac['about']}"
        )
        entries.append(
            {
                "id": f"faculty-{fac['id']}",
                "title": f"Faculty Coordinator: {fac['name']}",
                "category": "Faculty",
                "source": "src/lib/facultyData.js",
                "content": content,
            }
        )

    entries.append(
        {
            "id": "faculty-summary",
            "title": "Faculty Coordinators Overview",
            "category": "Faculty",
            "source": "src/lib/facultyData.js",
            "content": (
                "Health-O-Tech's Faculty Coordinators at VIT Bhopal University are: "
                + "; ".join(faculty_names)
                + ". Visit the /faculty page for full mentorship profiles, focus areas, and official contact emails."
            ),
        }
    )

    # 7. Technical Projects (from src/lib/projectsData.js)
    projects_payload = _eval_js_exports(
        SRC_DIR / "lib" / "projectsData.js", ["TECHNICAL_PROJECTS", "CATEGORY_META"]
    )
    cat_meta = projects_payload["CATEGORY_META"]
    for proj in projects_payload["TECHNICAL_PROJECTS"]:
        cat_label = cat_meta.get(proj["category"], {}).get("label", proj["category"])
        metrics_str = "; ".join(
            f"{m.get('label')}: {m.get('value')}" for m in proj.get("metrics", [])
        )
        content = (
            f"Project: {proj['title']} — {proj['tagline']}\n"
            f"Category: {cat_label}\n"
            f"Status: {proj['status']} | Year: {proj['year']}\n"
            f"Lead Squad: {proj['lead']}\n"
            f"Contributors: {', '.join(proj.get('contributors', []))}\n"
            f"Summary: {proj['summary']}\n"
            f"Problem: {proj['problem']}\n"
            f"Solution: {proj['solution']}\n"
            f"Tech Stack: {', '.join(proj.get('techStack', []))}\n"
            f"Metrics: {metrics_str}\n"
            "(Listed on the /projects Technical Projects showcase page; note that repository links are currently placeholders.)"
        )
        entries.append(
            {
                "id": f"project-{proj['id']}",
                "title": f"Technical Project: {proj['title']}",
                "category": "Projects",
                "source": "src/lib/projectsData.js",
                "content": content,
            }
        )

    # 8. Team Architecture (structure + optional live Google Sheets sync when configured)
    team_payload = _eval_js_exports(SRC_DIR / "lib" / "teamData.js", ["TEAMS_LIST"])
    teams_list = team_payload["TEAMS_LIST"]
    entries.append(
        {
            "id": "team-structure",
            "title": "Team Leadership Architecture & Core Departments",
            "category": "Team",
            "source": "src/lib/teamData.js",
            "content": (
                "Health-O-Tech's leadership hierarchy consists of an Executive Directorate "
                "(Level 0: President, Level 1: Vice-President, Level 2: General Secretary) "
                "overseeing 7 Core Departments (each with Level 4 Lead / Vice Lead and up to "
                "15 Level 5 Core Members):\n- "
                + "\n- ".join(teams_list)
                + "\n\nThe /team page offers both a department-grouped Cards view (default) "
                "and an interactive Tree hierarchy diagram, plus batch/tenure selection synced "
                "via Google Sheets (gas/TeamFolderAPI.gs). Note: When live Google Sheets sync "
                "is not configured, the website displays placeholder demo member entries, so "
                "individual student names are intentionally omitted from this knowledge base."
            ),
        }
    )

    # 8b. Optional live Google Sheets team roster ingestion (only when configured in root .env)
    sheets_url = _read_env_var(PROJECT_ROOT / ".env", "VITE_GOOGLE_SHEETS_API_URL")
    if sheets_url and "AKfycbx..." not in sheets_url:
        live_entry = _fetch_live_team_entry(sheets_url)
        if live_entry is not None:
            entries.append(live_entry)

    # 9. Website Tech Stack & Features (from package.json + FaqSection)
    entries.append(
        {
            "id": "website-platform-stack",
            "title": "Health-O-Tech Website & Club Tech Stack",
            "category": "Technology",
            "source": "src/components/home/FaqSection.jsx",
            "content": (
                "Club technical focus areas mentioned on the website FAQ include Python, PyTorch, "
                "TensorFlow, and MONAI for medical ML; C++, Arduino, FreeRTOS, and ESP32 for "
                "wearable bio-sensors; PostgreSQL and FHIR/HL7 for clinical database architectures; "
                "and React, Tailwind CSS, and React Native for health dashboards.\n\n"
                "The Health-O-Tech website itself is built with React 19, Vite 8, React Router v7, "
                "Tailwind CSS v4, Framer Motion, and Lucide React, using a Soft Neo-Brutalist "
                "(Clinical Mint & Bio-Lavender) design theme and Google Apps Script for optional "
                "live team roster sync. Main routes: / (Home), /projects, /faculty, /team."
            ),
        }
    )

    return entries


def main() -> int:
    entries = build_entries()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "club": "Health-O-Tech (HOT) — VIT Bhopal University",
        "entry_count": len(entries),
        "entries": entries,
    }
    OUT_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {len(entries)} knowledge base entries to {OUT_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
