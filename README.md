<div align="center">

  <img src="public/logo.png" alt="Health-O-Tech Logo" width="160" />

  # Health-O-Tech (HOT)
  ### Where Healthcare Meets Technology

  [![React](https://img.shields.io/badge/React-19.3-61DAFB?style=for-the-badge&logo=react&logoColor=black)](https://react.dev/)
  [![Vite](https://img.shields.io/badge/Vite-8.3-646CFF?style=for-the-badge&logo=vite&logoColor=white)](https://vitejs.dev/)
  [![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-v4-06B6D4?style=for-the-badge&logo=tailwindcss&logoColor=white)](https://tailwindcss.com/)
  [![Framer Motion](https://img.shields.io/badge/Framer_Motion-14.7-0055FF?style=for-the-badge&logo=framer&logoColor=white)](https://www.framer.com/motion/)
  [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg?style=for-the-badge)](LICENSE)

  <p align="center">
    Official website for <b>Health-O-Tech (HOT)</b> — the student health informatics and biomedical technology club at VIT Bhopal University.
  </p>

  <p align="center">
    <a href="#-about-health-o-tech">About</a> •
    <a href="#-core-domains">Domains</a> •
    <a href="#-key-features">Key Features</a> •
    <a href="#-tech-stack">Tech Stack</a> •
    <a href="#-getting-started">Getting Started</a> •
    <a href="#-project-structure">Structure</a> •
    <a href="#-contributing">Contributing</a> •
    <a href="#-license">License</a>
  </p>

</div>

---

## 🧬 About Health-O-Tech

**Health-O-Tech (HOT)** is a student-led organization at VIT Bhopal University focused on exploring the convergence of computer science, engineering, and health informatics. The club brings together students across various engineering disciplines to learn, build projects, conduct academic research, and organize campus health events like the annual *Run Riot* marathon.

---

## 🔬 Core Domains

The club's activities and student projects span six primary verticals:

| Domain | Focus Area | Technologies & Tools |
| :--- | :--- | :--- |
| **🧠 Generative AI & Health Analytics** | Building generative AI solutions, predictive healthcare models, and Python data-visualization pipelines (*Hack4Health*, *GenesisX*). | GenAI, Python, Healthcare Analytics, Model Optimization |
| **🏃 Public Health & Wellness Drives** | Campus-wide marathons, medical check-up camps, and hospital collaborations (*Run Riot*, *World Health Day*, *Doctor's Day*). | Run Riot, Health Camps, CardioQuest, Preventive Care |
| **💜 Mental Health & Disease Awareness** | Expert seminars and empathy-driven campaigns (*REVIVE*, *The Wall of Hope* w/ JNCHRC). | REVIVE, Cancer Awareness, JNCHRC, Counseling |
| **📊 Health Informatics & Bio-Systems** | Electronic health systems, physiological data interpretation, and biomedical challenges (*Cardiathon*). | Health Informatics, BHI Track, Clinical Data, Bio-Signals |
| **⚡ MedTech Hackathons & Ideathons** | 24-hour coding sprints, ideathons, and analytical arenas (*Hack4Health*, *GenesisX*, *Tech Siege*, *CardioQuest*). | Hack4Health, GenesisX, Tech Siege, Ideathons |
| **🎤 Industry & Startup Conclaves** | Connecting students with health-tech founders, clinicians, and educators (*PULSE 1.0*, *DigiQure*). | PULSE 1.0, DigiQure, Hospital Panels, Career Guidance |

---

## ✨ Key Features of the Platform

- **🎨 Soft Neo-Brutalist UI (Clinical Mint & Bio-Lavender)**: Light clinical-mint canvas (`#F3FAF7`) with crisp white cards (`#FFFFFF`), `2px solid #141414` borders, unblurred offset drop shadows (`4px 4px 0px #141414`), tactile sticker hover/active states, and pop accents (`#2EE59D` Mint, `#C4B5FD` Lavender, `#60A5FA` Sky).
- **🧲 Interactive Magnetic Polka-Dot Grid**: Global HTML5 Canvas background (`InteractiveDotGrid.jsx`) that repels and color-highlights dots around the cursor while respecting `prefers-reduced-motion`.
- **🏃 Featured Events Gallery**: Swipeable single-event carousel with card arrow controls, photo thumbnails, and a fullscreen gallery lightbox.
- **❓ Interactive FAQ Accordion**: Clean 2-column split FAQ section with smooth Framer Motion expand/collapse transitions and a mobile-friendly bottom inquiry prompt.
- **🎓 Faculty Coordinators Page (`/faculty`)**: Sequential showcase of the club's faculty coordinators (*Dr. Ashok Patel* and *Dr. Abha Trivedi*) with portraits, bios, official emails, and focus tags.
- **🤖 Hybrid AI Chatbot (`Ask AI`)**: Floating Soft Neo-Brutalist assistant powered by FastAPI + Static FAQ + two-stage Hybrid RAG (FAISS + BM25 + `ms-marco-MiniLM-L-6-v2` cross-encoder reranker) + local `google/flan-t5-small` + MMR whole-document summarizer (optional Ollama via `AI_ENGINE=ollama`), persistent chat history, inline paperclip / drag-and-drop **PDF, TXT, DOCX** uploads (with optional OCR hook), and expandable source citations. See [`chatbot/SETUP.md`](chatbot/SETUP.md).
- **🛠️ Technical Projects Showcase (`/projects`)**: Filterable, searchable registry of club builds with summary metric cards, category pills, and a detailed Problem/Solution modal.
- **👥 Multi-Tenure Team Architecture (`/team`)**:
  - **Cards / Tree View Toggle**: Defaults to a responsive department-grouped **Cards** view with filter pills, with a one-click switch to the Eraser-style **Tree** hierarchy diagram.
  - **Two-Tone Member Modal**: Split header/body modal with overlapping circular avatar, quote, academic badges, and social links.
  - **Real-Time Search & Google Sheets Sync**: Instant filtering across members, roles, departments, batches, and branches, synced via Google Apps Script with local fallback data.
- **📬 Inquiry & Alumni Update Desk**: Specific subject routing (including *Project Submission* and *Alumni Status & Team Data Update* with graduation year/current role fields) and one-tap **Open Gmail (New Tab)** via Google AccountChooser or **Open Email App** (`mailto:`) for desktop, Android, and iOS.

---

## 🛠️ Tech Stack

- **Frontend Framework**: [React 19](https://react.dev/)
- **Build Tool**: [Vite 8](https://vitejs.dev/)
- **Routing**: [React Router DOM v7](https://reactrouter.com/)
- **Styling**: [Tailwind CSS v4](https://tailwindcss.com/) (`@tailwindcss/vite`) + CSS Custom Properties
- **Motion & Animations**: [Framer Motion](https://www.framer.com/motion/)
- **Iconography**: [Lucide React](https://lucide.dev/)
- **Data Integration**: Google Apps Script Web App (syncing multi-tenure Google Sheets from Drive)
- **Typography**: [Plus Jakarta Sans](https://fonts.google.com/specimen/Plus+Jakarta+Sans) & [Inter](https://fonts.google.com/specimen/Inter) (`tabular-nums` for metrics)

---

## 🚀 Getting Started

### Prerequisites

- [Node.js](https://nodejs.org/) (**18.x** or higher recommended)
- `npm` (comes with Node.js) or `pnpm` / `yarn`

### 1. Clone the Repository

```bash
git clone https://github.com/vikalp1817243/Health-O-Tech-Webiste.git
cd Health-O-Tech-Webiste
```

### 2. Install Dependencies

```bash
npm install
```

### 3. Configure Environment Variables (Optional)

Copy the example environment configuration:

```bash
cp .env.example .env
```

To sync live team data from your Google Drive folder, add your Google Apps Script Web App URL to `.env`:

```env
VITE_GOOGLE_SHEETS_API_URL=https://script.google.com/macros/s/YOUR_DEPLOYMENT_ID/exec
```

> **Note**: If `VITE_GOOGLE_SHEETS_API_URL` is omitted, the application automatically uses comprehensive local fallback data in `src/lib/teamData.js`.

### 4. Start the Development Server

```bash
npm run dev
```

Open `http://localhost:5173` in your browser.

### 5. Build for Production

```bash
npm run build
```

Preview the production build:

```bash
npm run preview
```

---

## 📁 Project Structure

```text
Health-O-Tech-Webiste/
├── .agents/                    # Agent skills & development conventions
│   └── skills/
│       └── health-o-tech-dev/  # Guidelines and design tokens
├── chatbot/                    # Hybrid AI Chatbot backend (FastAPI + FAISS + Reranker + Flan-T5)
│   ├── app/                    # API, FAQ engine, vector store, reranker, local engine, document loader
│   ├── knowledge_base/         # Curated FAQs, extracted website_kb.json, bundled overview doc
│   ├── scripts/                # build_kb.py, test_chatbot.py, eval_rag.py
│   ├── Dockerfile              # CPU-friendly container with optional Tesseract OCR
│   ├── requirements.txt        # Free, open-source Python dependencies
│   └── SETUP.md                # Chatbot setup, evaluation, and deployment guide
├── gas/                        # Google Apps Script API source
│   └── TeamFolderAPI.gs        # Multi-sheet Google Drive sync script
├── public/                     # Static assets (logos, video, event photos)
│   ├── banner.jpg
│   ├── dna.mp4
│   ├── logo.png
│   └── events/
│       └── run-riot-26/        # Marathon event photo assets
├── src/
│   ├── components/             # Reusable UI components
│   │   ├── faculty/            # Faculty coordinator profile card (FacultyProfile.jsx)
│   │   ├── home/               # Home sections (Hero, About, Domains, Events, Milestones, FAQ, Join)
│   │   ├── projects/           # Projects page components (ProjectCard, ProjectModal)
│   │   ├── team/               # Team page components (EraserHierarchyChart, MemberCard, MemberModal)
│   │   ├── ui/                 # Shared UI elements (Icons.jsx, InteractiveDotGrid.jsx)
│   │   ├── Footer.jsx          # Site footer
│   │   ├── Navbar.jsx          # Top navigation bar
│   │   └── ScrollToTop.jsx     # Floating back-to-top button
│   ├── lib/
│   │   ├── chatbotApi.js       # Fetch/SSE streaming client for the Hybrid AI Chatbot backend
│   │   ├── eventsData.js       # Chronological real club events registry (2023–2026)
│   │   ├── facultyData.js      # Faculty coordinators registry
│   │   ├── projectsData.js     # Technical team projects registry & category metadata
│   │   ├── teamData.js         # Team data fetching, caching, and fallback data
│   │   └── utils.js            # Shared utility functions
│   ├── pages/                  # Page route components
│   │   ├── Faculty.jsx         # Faculty coordinators page (/faculty)
│   │   ├── Home.jsx            # Main landing page (/)
│   │   ├── Project.jsx         # Technical projects page (/projects)
│   │   ├── Team.jsx            # Team cards & hierarchy page (/team)
│   │   └── NotFound.jsx        # 404 error page
│   ├── App.jsx                 # Route configurations and layout wrapper
│   ├── neobrutalism.css        # Soft Neo-Brutalist design tokens, primitives, and utilities
│   └── main.jsx                # Application entry point
├── .env.example                # Sample environment file
├── .gitignore                  # Git ignore rules
├── eslint.config.js            # ESLint flat configuration
├── index.html                  # HTML entry point with web fonts
├── LICENSE                     # MIT License
├── package.json                # Project dependencies and npm scripts
└── vite.config.js              # Vite configuration with Tailwind CSS v4
```

---

## 🤝 Contributing

Contributions are welcome! Please follow these steps:

1. **Fork** the repository
2. **Create** a feature branch:
   ```bash
   git checkout -b feature/your-feature-name
   ```
3. **Commit** your changes:
   ```bash
   git commit -m "feat: describe your change"
   ```
4. **Push** to your branch:
   ```bash
   git push origin feature/your-feature-name
   ```
5. **Open** a Pull Request against the `main` branch

---

## 📄 License

Distributed under the **MIT License**. See [`LICENSE`](LICENSE) for more information.

---

<div align="center">
  <sub>Built by <b>Health-O-Tech (HOT)</b> • Vellore Institute of Technology, Bhopal</sub>
</div>
