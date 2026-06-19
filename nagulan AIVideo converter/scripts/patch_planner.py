from __future__ import annotations
from pathlib import Path
import re
PATH = Path('app/agents/planning_agent.py')
def _has(lines: list[str], needle: str) -> bool:
    return any(needle in ln for ln in lines)
def main() -> None:
    raw = PATH.read_text(encoding='utf-8')
    nl = '\r\n' if '\r\n' in raw else '\n'
    lines = raw.replace('\r\n', '\n').split('\n')
    changed = False
    # --- 1) Fallback timing: remove 45s cap and keep total close to duration ---
    for i, ln in enumerate(lines):
        if 'seconds_per_scene = max(8, min(45, total_seconds // scene_count))' in ln:
            lines[i] = '    seconds_per_scene = max(8, total_seconds // scene_count)'
            if not _has(lines[i : i + 8], 'FALLBACK_TIMING_PATCH_V1'):
                insert = [
                    '',
                    '    # FALLBACK_TIMING_PATCH_V1',
                    '    remainder_seconds = int(total_seconds - (int(seconds_per_scene) * int(scene_count)))',
                    '    remainder_seconds = max(0, remainder_seconds)',
                ]
                lines[i + 1 : i + 1] = insert
            changed = True
            break
    # --- 2) Fallback outline: ensure enough sections to build multi-scene plan ---
    for i, ln in enumerate(lines):
        if 'sections = _extract_sections(content)' in ln:
            # Find the line that sets the single fallback section.
            j = -1
            for k in range(i, min(i + 8, len(lines))):
                if 'sections = [(' in lines[k] and 'Overview' in lines[k]:
                    j = k
                    break
            if j != -1 and not _has(lines[j : j + 60], 'FALLBACK_OUTLINE_PATCH_V1'):
                inject = [
                    '',
                    '    # FALLBACK_OUTLINE_PATCH_V1',
                    '    # If the input is short (no headings/sections), pad sections so the UI shows a real plan.',
                    '    lines0 = _clean_lines(content)',
                    '    topic_line = lines0[0] if lines0 else ""',
                    '    topic = re.sub(r"(?i)^(explain|describe|tell me about|what is|write about|make a video about|create a video about|summarize)\\s+", "", topic_line).strip(" .:-")',
                    '    if not topic:',
                    '        topic = "Generated Video"',
                    '',
                    '    # If we only extracted a single generic section, replace it with a simple multi-scene outline.',
                    '    if len(sections) == 1 and (sections[0][0] or "").strip().lower() in {"overview"}:',
                    '        outline = ["Hook", "What It Is", "How It Works", "Everyday Examples", "Benefits", "Limits", "Safety & Ethics", "Takeaway"]',
                    '        sections = [(t, f"A short, beginner-friendly explanation of {topic}. Section: {t}.") for t in outline]',
                    '',
                    '    # Pad sections up to the requested scene_count.',
                    '    if len(sections) < int(scene_count):',
                    '        outline = ["Hook", "What It Is", "How It Works", "Everyday Examples", "Benefits", "Limits", "Safety & Ethics", "Takeaway"]',
                    '        existing = {str(t or "").strip().lower() for t, _ in sections}',
                    '        for t in outline:',
                    '            if len(sections) >= int(scene_count):',
                    '                break',
                    '            key = t.strip().lower()',
                    '            if key in existing:',
                    '                continue',
                    '            sections.append((t, f"A short, beginner-friendly explanation of {topic}. Section: {t}."))',
                    '            existing.add(key)',
                    '        while len(sections) < int(scene_count):',
                    '            n = len(sections) + 1',
                    '            sections.append((f"Scene {n}", f"A short, beginner-friendly explanation of {topic}."))',
                ]
                lines[j + 1 : j + 1] = inject
                changed = True
            break
    # --- 3) Add remainder seconds to last scene in fallback ---
    if _has(lines, 'FALLBACK_TIMING_PATCH_V1') and not _has(lines, 'remainder_seconds if i == len(picked) - 1'):
        for i, ln in enumerate(lines):
            if 'seconds=int(seconds_per_scene),' in ln:
                lines[i] = '                seconds=int(seconds_per_scene + (remainder_seconds if i == len(picked) - 1 else 0)),'
                changed = True
                break
    # --- 4) Title patch: avoid "Explain ... — Highlights" ---
    if not _has(lines, 'TITLE_PATCH_V1'):
        for i, ln in enumerate(lines):
            if 'title = f"{lines[0].strip()} — Highlights"' in ln:
                # Replace this single line with a small block.
                indent = ln.split('t')[0]  # crude but keeps same indentation
                repl = [
                    f'{indent}# TITLE_PATCH_V1',
                    f'{indent}first = lines[0].strip()',
                    f'{indent}if re.match(r"(?i)^(explain|describe|write|tell|create|generate|make|summarize)\\b", first):',
                    f'{indent}    title = topic.title()',
                    f'{indent}else:',
                    f'{indent}    title = f"{first} — Highlights"',
                ]
                lines[i : i + 1] = repl
                changed = True
                break
    # --- 5) OpenAI short-plan guard ---
    if not _has(lines, 'OPENAI_SHORT_PLAN_GUARD_V1'):
        old = [
            '                return self._call_with_timeout(',
            '                    lambda: self._create_plan_openai(content=content, prompt=prompt, duration_minutes=duration_minutes),',
            '                    timeout_s=25.0,',
            '                )',
        ]
        for i in range(0, len(lines) - len(old)):
            if lines[i : i + len(old)] == old:
                new = [
                    '                # OPENAI_SHORT_PLAN_GUARD_V1',
                    '                plan = self._call_with_timeout(',
                    '                    lambda: self._create_plan_openai(content=content, prompt=prompt, duration_minutes=duration_minutes),',
                    '                    timeout_s=25.0,',
                    '                )',
                    '                if not getattr(plan, "scenes", None) or len(plan.scenes) < 3:',
                    '                    return _fallback_plan(content, prompt, duration_minutes=duration_minutes)',
                    '                return plan',
                ]
                lines[i : i + len(old)] = new
                changed = True
                break
    if not changed:
        print('no_changes')
        return
    PATH.with_suffix(PATH.suffix + '.bak').write_text(raw, encoding='utf-8')
    PATH.write_text(nl.join(lines), encoding='utf-8')
    print('patched')
if __name__ == '__main__':
    main()
