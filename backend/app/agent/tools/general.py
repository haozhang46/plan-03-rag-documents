"""General-purpose tools for ReAct agent."""
from langchain_core.tools import tool
from app.web.searxng_client import SearXNGClient
from app.web.bing_client import bing_search, format_bing_results
from app.agent.tools.ask_question import ask_question
from app.agent.tools.run_python import run_python as _run_python_exec
from app.skills.registry import SkillRegistry
from app.skills.models import SkillMeta, SkillType, SkillVisibility
from app.config import get_settings
from pathlib import Path

NL = chr(92) + chr(110)


@tool
def web_search(query: str, source: str = "auto") -> str:
    """Search the internet for current information. source can be 'auto' (try all available), 'bing', or 'searxng'. If one source fails, the tool tries alternatives automatically."""
    errors = []

    # Try SearXNG
    if source in ("auto", "searxng"):
        try:
            client = SearXNGClient()
            results = client.search(query, top_k=5)
            if results:
                out = []
                for i, r in enumerate(results, 1):
                    out.append(f"{i}. {r.title}")
                    out.append(f"   URL: {r.url}")
                    if r.snippet:
                        out.append(f"   {r.snippet}")
                return NL.join(out)
        except Exception as e:
            errors.append(f"searxng: {e}")

    # Fallback: direct Bing (accessible from China)
    if source in ("auto", "bing"):
        try:
            results = bing_search(query, top_k=5)
            if results:
                return format_bing_results(results)
            errors.append("bing: no results")
        except Exception as e:
            errors.append(f"bing: {e}")

    if errors:
        return f"Web search failed:{NL}{NL.join(errors)}"
    return "No results found."


@tool
def bilibili_search(keyword: str, page: int = 1) -> str:
    """Search Bilibili for videos or content by keyword."""
    try:
        bing_result = web_search.invoke({"query": f"bilibili {keyword} 视频", "source": "bing"})
        return bing_result
    except Exception as e:
        return f"Bilibili search failed: {e}"


@tool
def run_python(code: str) -> str:
    """Execute Python code and return stdout/stderr."""
    result = _run_python_exec(code, hardened=False)
    parts = []
    if result.get("stdout"):
        parts.append("STDOUT:" + NL + result["stdout"])
    if result.get("stderr"):
        parts.append("STDERR:" + NL + result["stderr"])
    if result.get("error"):
        parts.append("ERROR: " + result["error"])
    return NL.join(parts) if parts else "(no output)"


@tool
def create_plan(steps: list[str]) -> str:
    """Create a multi-step plan for a complex task. BEFORE calling this, if the user's request is ambiguous or missing details (e.g. which stock, what time range, which location), ask the user clarifying questions first — do NOT guess. Once all details are clear, create the plan and execute each step."""
    n = len(steps)
    step_lines = [f"  Step {i+1}. {s}" for i, s in enumerate(steps)]
    plan_str = NL.join(step_lines)
    preamble = f"Plan created with {n} steps:"
    return preamble + NL + plan_str + NL + NL + "Start executing step 1."


@tool
def find_skill(query: str) -> str:
    """Search available skills by name, description, or triggers. Returns matching skills. If the user's need is vague, ask clarifying questions before searching."""
    registry = SkillRegistry()
    try:
        all_skills = registry.list_l1()
    except Exception as e:
        return f"Failed to list skills: {e}"
    q = query.lower().strip()
    if not q:
        parts = [f"  {s.name}: {s.description}" for s in all_skills]
        return "Available skills:" + NL + NL.join(parts)
    matches = []
    for s in all_skills:
        if q in s.name.lower() or q in s.description.lower():
            matches.append(s)
            continue
        for t in s.triggers:
            if q in t.lower():
                matches.append(s)
                break
    if not matches:
        return f'No skills found matching "{query}".'
    parts = []
    for s in matches:
        trig = ", ".join(s.triggers)
        parts.append(f"  {s.name} ({s.skill_type.value}): {s.description}")
        if trig:
            parts.append(f"      triggers: {trig}")
    return f"Found {len(matches)} skill(s):" + NL + NL.join(parts)


@tool
def create_skill(name: str, description: str, instruction: str, triggers: list[str] = []) -> str:
    """Create a new skill with instructions. Saved and registered for future use."""
    settings = get_settings()
    skills_root = Path(settings.skills_root)
    skill_dir = skills_root / name
    if skill_dir.exists():
        return f'Skill "{name}" already exists.'
    skill_dir.mkdir(parents=True, exist_ok=True)
    frontmatter = (
        "---" + NL
        + f"name: {name}" + NL
        + f'description: "{description}"' + NL
        + "---" + NL + NL
    )
    (skill_dir / "SKILL.md").write_text(frontmatter + instruction + NL, encoding="utf-8")
    reg = SkillRegistry()
    try:
        reg.register(SkillMeta(
            name=name, description=description,
            path=f"{name}/SKILL.md",
            skill_type=SkillType.instruction,
            visibility=SkillVisibility.public,
            triggers=triggers,
        ))
    except Exception as e:
        return f'Skill file created but register error: {e}'
    trig_str = ", ".join(triggers)
    return f'Skill "{name}" created and registered.' + NL + f"Triggers: {trig_str}"


@tool
def find_skill_online(query: str) -> str:
    """Search for downloadable skills in the online catalog. Returns matching skills with their download URLs. If the user's need is vague, ask clarifying questions first."""
    settings = get_settings()
    catalog_path = Path(settings.skills_root) / "catalog.json"
    if not catalog_path.is_file():
        return "Online catalog not found. Try find_skill to search local skills instead."
    import json
    try:
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    except Exception as e:
        return f"Failed to read catalog: {e}"
    all_skills = catalog.get("skills", [])
    if not all_skills:
        return "No skills in catalog."
    q = query.lower().strip()
    if not q:
        parts = [f"  {s['name']}: {s['description']}" for s in all_skills]
        return "Available skills in catalog:" + NL + NL.join(parts)
    matches = []
    for s in all_skills:
        if q in s["name"].lower() or q in s["description"].lower():
            matches.append(s)
            continue
        for t in s.get("triggers", []):
            if q in t.lower():
                matches.append(s)
                break
    if not matches:
        return f'No online skills found matching "{query}".'
    parts = []
    for s in matches:
        trig = ", ".join(s.get("triggers", []))
        parts.append(f"  {s['name']}: {s['description']}")
        parts.append(f"      download: {s['url']}")
        if trig:
            parts.append(f"      triggers: {trig}")
    return f"Found {len(matches)} online skill(s):" + NL + NL.join(parts)


@tool
def install_skill(url: str, name: str) -> str:
    """Download a skill SKILL.md from a URL and register it on the server. The URL should point to a raw SKILL.md file."""
    import httpx
    settings = get_settings()
    skills_root = Path(settings.skills_root)
    skill_dir = skills_root / name
    if skill_dir.exists():
        return f'Skill "{name}" already exists on server.'
    try:
        resp = httpx.get(url, timeout=15)
        resp.raise_for_status()
        content = resp.text
    except Exception as e:
        return f"Failed to download from {url}: {e}"
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(content, encoding="utf-8")
    reg = SkillRegistry()
    try:
        reg.register(SkillMeta(
            name=name,
            description=f"Installed from {url}",
            path=f"{name}/SKILL.md",
            skill_type=SkillType.instruction,
            visibility=SkillVisibility.public,
            triggers=[name.replace("-", " ")],
        ))
    except Exception as e:
        return f'Downloaded but register error: {e}'
    return f'Skill "{name}" installed and registered from {url}.'


@tool
def ragflow_list_datasets() -> str:
    """List all available RAGFlow knowledge base datasets with their IDs and names."""
    from app.rag.ragflow_client import RagFlowClient
    try:
        client = RagFlowClient()
        ds = client.list_datasets()
        if not ds:
            return "No datasets found."
        parts = [f"  {d.name} (id: {d.id})" for d in ds]
        return "RAGFlow datasets:" + NL + NL.join(parts)
    except Exception as e:
        return f"Failed to list datasets: {e}"


@tool
def ragflow_save_search(topic: str, content: str, dataset_name: str = "web-search-results") -> str:
    """Save web search results or other information into a RAGFlow knowledge base dataset for future retrieval.
    Creates the dataset if it doesn't exist."""
    from app.rag.ragflow_client import RagFlowClient
    client = RagFlowClient()
    try:
        # Check if dataset exists
        datasets = client.list_datasets()
        ds_id = None
        for d in datasets:
            if d.name == dataset_name:
                ds_id = d.id
                break
        if not ds_id:
            ds_id = client.create_dataset(dataset_name, f"Web search results: {topic}")
        doc_id = client.upload_text(ds_id, topic, content)
        return f'Saved to RAGFlow dataset "{dataset_name}" (dataset_id: {ds_id}, document_id: {doc_id})'
    except Exception as e:
        return f"Failed to save to RAGFlow: {e}"


@tool
def ragflow_query(question: str, dataset_name: str = "") -> str:
    """Query the RAGFlow knowledge base to retrieve relevant information. If dataset_name is empty, searches all datasets."""
    from app.rag.ragflow_client import RagFlowClient
    client = RagFlowClient()
    try:
        datasets = client.list_datasets()
        if not datasets:
            return "No RAGFlow datasets available."
        ds_ids = []
        if dataset_name:
            for d in datasets:
                if dataset_name.lower() in d.name.lower():
                    ds_ids.append(d.id)
            if not ds_ids:
                return f'No dataset found matching "{dataset_name}". Available: {", ".join(d.name for d in datasets)}'
        else:
            ds_ids = [d.id for d in datasets]
        chunks = client.retrieve(question, ds_ids, top_k=5)
        if not chunks:
            return f"No relevant results found in RAGFlow for: {question}"
        out = []
        seen = set()
        for c in chunks:
            key = (c.document_name or "", c.content[:100])
            if key in seen:
                continue
            seen.add(key)
            source = f" [{c.document_name}]" if c.document_name else ""
            out.append(f"• {c.content[:300]}{source} (score: {c.score:.2f})")
        return "RAGFlow results:" + NL + NL.join(out[:5])
    except Exception as e:
        return f"RAGFlow query failed: {e}"


@tool
def smart_search(query: str) -> str:
    """Smart search: first queries RAGFlow knowledge base, then falls back to web search if no good results found."""
    from app.rag.ragflow_client import RagFlowClient
    client = RagFlowClient()
    try:
        datasets = client.list_datasets()
        if datasets:
            ds_ids = [d.id for d in datasets]
            chunks = client.retrieve(query, ds_ids, top_k=3)
            if chunks:
                out = []
                seen = set()
                for c in chunks:
                    key = (c.document_name or "", c.content[:80])
                    if key in seen:
                        continue
                    seen.add(key)
                    source = f" [{c.document_name}]" if c.document_name else ""
                    out.append(f"• {c.content[:400]}{source}")
                rag_results = "RAGFlow results:" + NL + NL.join(out[:3])
                # Check if RAG results are sufficient (non-empty, reasonable content)
                total_len = sum(len(c.content) for c in chunks[:3])
                if total_len > 50:
                    return rag_results + NL + NL + "For more information, you can also try web_search separately."
    except Exception:
        pass  # RAG failed, fall through to web search

    # Fallback to web search
    return web_search.invoke({"query": query, "source": "auto"})


def build_general_tools() -> list:
    return [web_search, run_python, create_plan, find_skill, create_skill, find_skill_online, install_skill, bilibili_search, ragflow_list_datasets, ragflow_save_search, ragflow_query, smart_search, ask_question]
