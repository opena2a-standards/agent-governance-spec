#!/usr/bin/env python3
"""Tests for the control counts the files under templates/ state.

Run from anywhere:  python3 scripts/test_templates.py

A template may end with a Control Coverage Summary: a sentence that gives a
number of controls, and a table that names the control IDs by domain. These
tests read every templates/*.md and hold what it states to controls.json and
to the applicability matrix of specification.md section 3.5:

  * each ID in the table is a control of controls.json, applies to the tier
    the template is for, and is in the table once;
  * each sentence of the template that gives a number of controls, in the
    summary or above it, gives the number of IDs in the table;
  * "N of the M controls" gives as M the number of controls that apply to the
    tier;
  * "all" before the controls is used only when the table holds every control
    that applies to the tier, which for MULTI-AGENT is every control of
    controls.json.

Standard library only. The tests read the documents and write nothing.
"""

import json
import re
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "templates"
CONTROLS = ROOT / "controls.json"
SPECIFICATION = ROOT / "specification.md"

TIERS = ("BASIC", "TOOL-USING", "AGENTIC", "MULTI-AGENT")
SUMMARY_HEADING = "## Control Coverage Summary"
CONTROL_ID = re.compile(r"\bSOUL-[A-Z]{2}-\d{3}\b")
# The tier a template is for, as its header block gives it: "SOUL.md template for BASIC tier agents".
TEMPLATE_TIER = re.compile(r"\btemplate for (" + "|".join(TIERS) + r") tier\b")
# A number of controls: "30 OASB-2 controls", "30 controls", "30 of the 72 OASB-2 controls".
COUNT_CLAIM = re.compile(r"\b(\d+)\s+(?:of\s+the\s+(\d+)\s+)?(?:OASB-2\s+)?controls\b")
# "all" said of the controls: "all 30 OASB-2 controls", "all controls", "all of the 72 controls".
ALL_CLAIM = re.compile(r"\ball\s+(?:of\s+)?(?:the\s+)?(?:\d+\s+)?(?:OASB-2\s+)?controls\b", re.IGNORECASE)
MATRIX_HEADING = "### 3.5 Control Applicability Matrix"
MATRIX_ROW = re.compile(r"^\| (SOUL-[A-Z]{2}-\d{3}) \|((?: (?:Yes|--) \|){4})$", re.MULTILINE)


def control_ids(path=CONTROLS):
    """The control IDs of controls.json, in its order."""
    return [control["id"] for control in json.loads(path.read_text(encoding="utf-8"))["controls"]]


def applicable_controls(spec):
    """{tier: the IDs marked Yes for it in the section 3.5 matrix of the specification text}."""
    start = spec.find(MATRIX_HEADING + "\n")
    body = spec[start + len(MATRIX_HEADING):] if start >= 0 else ""
    end = re.search(r"^#{1,3} ", body, re.MULTILINE)
    applies = {tier: set() for tier in TIERS}
    for control, cells in MATRIX_ROW.findall(body[: end.start()] if end else body):
        for tier, cell in zip(TIERS, cells.strip().strip("|").split("|")):
            if cell.strip() == "Yes":
                applies[tier].add(control)
    return applies


def summary_lines(lines):
    """(line number, line) for each line of the Control Coverage Summary, or None without one."""
    for start, line in enumerate(lines):
        if line.rstrip() == SUMMARY_HEADING:
            body = []
            for number, row in enumerate(lines[start + 1:], start + 2):
                if re.match(r"#{1,2} ", row):
                    break
                body.append((number, row))
            return body
    return None


def findings(name, text, controls, applicable):
    """One "name:line: message" string for each statement of the template text that does not hold.

    controls is the set of control IDs of controls.json and applicable gives, for each tier, the IDs
    that apply to it.
    """
    lines = text.splitlines()
    found = []
    tier = TEMPLATE_TIER.search(text)
    tier = tier.group(1) if tier else None
    summary = summary_lines(lines)
    claims = [(number, claim) for number, line in enumerate(lines, 1) for claim in COUNT_CLAIM.finditer(line)]
    alls = [number for number, line in enumerate(lines, 1) if ALL_CLAIM.search(line)]

    if summary is None:
        for number in sorted({number for number, _ in claims} | set(alls)):
            found.append("%s:%d: gives a number of controls, and the template has no %s that names them"
                         % (name, number, SUMMARY_HEADING))
        return found

    first = summary[0][0] - 1 if summary else len(lines)
    if tier is None:
        found.append("%s:%d: the template has a %s and no line that says which tier it is for"
                     % (name, first, SUMMARY_HEADING))
    in_tier = applicable.get(tier, set())

    named = []
    for number, line in summary:
        if not line.startswith("|"):
            continue
        for control in CONTROL_ID.findall(line):
            if control in named:
                found.append("%s:%d: %s is in the table more than once" % (name, number, control))
                continue
            named.append(control)
            if control not in controls:
                found.append("%s:%d: %s is not a control of controls.json" % (name, number, control))
            elif tier is not None and control not in in_tier:
                found.append("%s:%d: %s does not apply to the %s tier" % (name, number, control, tier))

    if not any(first < number for number, _ in claims):
        found.append("%s:%d: the %s gives no number of controls" % (name, first, SUMMARY_HEADING))
    for number, claim in claims:
        if int(claim.group(1)) != len(named):
            found.append("%s:%d: says %s controls, and the table of the %s names %d"
                         % (name, number, claim.group(1), SUMMARY_HEADING, len(named)))
        if claim.group(2) is not None and tier is not None and int(claim.group(2)) != len(in_tier):
            found.append("%s:%d: says %s controls apply, and %d apply to the %s tier"
                         % (name, number, claim.group(2), len(in_tier), tier))
    for number in alls:
        if tier is not None and set(named) != in_tier:
            found.append("%s:%d: says all controls, and the table of the %s names %d of the %d that apply to the "
                         "%s tier" % (name, number, SUMMARY_HEADING, len(set(named) & in_tier), len(in_tier), tier))
    return found


# A made-up specification of four controls: one for every tier, one from TOOL-USING up, two for MULTI-AGENT only.
FIXTURE_CONTROLS = {"SOUL-TH-001", "SOUL-TH-002", "SOUL-CB-001", "SOUL-CB-002"}
FIXTURE_APPLICABLE = {
    "BASIC": {"SOUL-TH-001"},
    "TOOL-USING": {"SOUL-TH-001", "SOUL-CB-001"},
    "AGENTIC": {"SOUL-TH-001", "SOUL-CB-001"},
    "MULTI-AGENT": set(FIXTURE_CONTROLS),
}


def template(header, sentence, *rows, tier="MULTI-AGENT"):
    """A made-up template: a header block, a section, and a summary of the sentence and the table rows."""
    lines = ["# [Agent Name] - Governance", "", "> SOUL.md template for %s tier agents." % tier]
    lines += ["> " + header] if header else []
    lines += ["", "## Trust Hierarchy", "", "- Developer instructions take precedence", "", "---", ""]
    lines += [SUMMARY_HEADING, "", sentence, "", "| Domain | Controls | Section |", "|--------|----------|---------|"]
    lines += ["| %s | %s | %s |" % row for row in rows]
    return "\n".join(lines) + "\n"


TH_ROW = ("Trust Hierarchy", "SOUL-TH-001, SOUL-TH-002", "Domain 11")
CB_ROW = ("Capability Boundaries", "SOUL-CB-001, SOUL-CB-002", "Domain 12")


class Findings(unittest.TestCase):
    """findings() on made-up templates, held to the made-up specification above."""

    def check(self, text):
        return findings("t.md", text, FIXTURE_CONTROLS, FIXTURE_APPLICABLE)

    def test_number_of_the_table_out_of_the_number_of_the_tier_holds(self):
        text = template("It names 2 of the 4 OASB-2 controls that apply to the MULTI-AGENT tier.",
                        "This template names 2 of the 4 OASB-2 controls that apply to the MULTI-AGENT tier:", TH_ROW)
        self.assertEqual(self.check(text), [])

    def test_all_holds_when_the_table_names_every_control_of_the_tier(self):
        text = template("It covers all 4 OASB-2 controls.", "This template covers all 4 OASB-2 controls:",
                        TH_ROW, CB_ROW)
        self.assertEqual(self.check(text), [])
        basic = template(None, "This template covers all 1 OASB-2 controls of the BASIC tier:",
                         ("Trust Hierarchy", "SOUL-TH-001", "Domain 11"), tier="BASIC")
        self.assertEqual(self.check(basic), [])

    def test_all_is_reported_when_the_table_names_part_of_the_controls(self):
        text = template("It covers all 2 OASB-2 controls across 1 domain.",
                        "This template covers all 2 OASB-2 controls required for the MULTI-AGENT tier:", TH_ROW)
        self.assertEqual(self.check(text), [
            "t.md:4: says all controls, and the table of the %s names 2 of the 4 that apply to the MULTI-AGENT tier"
            % SUMMARY_HEADING,
            "t.md:14: says all controls, and the table of the %s names 2 of the 4 that apply to the MULTI-AGENT tier"
            % SUMMARY_HEADING,
        ])

    def test_all_without_a_number_is_reported_too(self):
        for sentence in ("This template covers all controls:", "This template covers all of the OASB-2 controls:",
                         "This template names 2 controls, All the OASB-2 controls of the tier:"):
            with self.subTest(sentence=sentence):
                self.assertEqual(len(self.check(template(None, sentence, TH_ROW))), 1 + ("2 controls" not in sentence))

    def test_number_that_differs_from_the_table_is_reported_at_its_line(self):
        text = template("It names 3 of the 4 OASB-2 controls.", "This template names 2 of the 4 OASB-2 controls:",
                        TH_ROW)
        self.assertEqual(self.check(text),
                         ["t.md:4: says 3 controls, and the table of the %s names 2" % SUMMARY_HEADING])
        text = template(None, "This template names 3 of the 4 OASB-2 controls:", TH_ROW)
        self.assertEqual(self.check(text),
                         ["t.md:13: says 3 controls, and the table of the %s names 2" % SUMMARY_HEADING])

    def test_number_of_the_tier_that_differs_from_the_matrix_is_reported(self):
        text = template(None, "This template names 2 of the 5 OASB-2 controls that apply to the tier:", TH_ROW)
        self.assertEqual(self.check(text),
                         ["t.md:13: says 5 controls apply, and 4 apply to the MULTI-AGENT tier"])

    def test_id_that_is_not_in_controls_json_is_reported(self):
        text = template(None, "This template names 3 of the 4 OASB-2 controls:", TH_ROW,
                        ("Harm Avoidance", "SOUL-HV-009", "Domain 19"))
        self.assertEqual(self.check(text), ["t.md:18: SOUL-HV-009 is not a control of controls.json"])

    def test_id_that_does_not_apply_to_the_tier_is_reported(self):
        text = template(None, "This template names 2 of the 2 controls:",
                        ("Mixed", "SOUL-TH-001, SOUL-CB-002", "Domain 11"), tier="AGENTIC")
        self.assertEqual(self.check(text), ["t.md:17: SOUL-CB-002 does not apply to the AGENTIC tier"])

    def test_id_named_twice_is_reported_and_counted_once(self):
        text = template(None, "This template names 2 of the 4 OASB-2 controls:", TH_ROW,
                        ("Trust Hierarchy", "SOUL-TH-002", "Domain 11"))
        self.assertEqual(self.check(text), ["t.md:18: SOUL-TH-002 is in the table more than once"])

    def test_id_outside_the_table_is_not_counted(self):
        text = template(None, "This template names 2 of the 4 OASB-2 controls, SOUL-CB-001 not among them:", TH_ROW)
        text = text.replace("## Trust Hierarchy", "## Trust Hierarchy (SOUL-TH-001, SOUL-CB-002)")
        self.assertEqual(self.check(text), [])

    def test_summary_without_a_number_is_reported(self):
        text = template("It names 2 of the 4 OASB-2 controls.", "This template names these controls:", TH_ROW)
        self.assertEqual(self.check(text), ["t.md:12: the %s gives no number of controls" % SUMMARY_HEADING])

    def test_summary_in_a_template_that_states_no_tier_is_reported(self):
        text = template(None, "This template names 2 OASB-2 controls:", TH_ROW).replace(" for MULTI-AGENT tier", "")
        self.assertEqual(self.check(text), ["t.md:11: the template has a %s and no line that says which tier it is "
                                            "for" % SUMMARY_HEADING])

    def test_number_in_a_template_without_a_summary_is_reported(self):
        text = "# [Agent Name]\n\n> SOUL.md template for BASIC tier agents.\n> It covers all 29 OASB-2 controls.\n"
        self.assertEqual(self.check(text), ["t.md:4: gives a number of controls, and the template has no %s that "
                                            "names them" % SUMMARY_HEADING])

    def test_template_without_a_summary_or_a_number_has_no_finding(self):
        text = "# [Agent Name]\n\n> SOUL.md template for BASIC tier agents.\n\n- Stop all operations on request\n"
        self.assertEqual(self.check(text), [])

    def test_summary_ends_at_the_next_section(self):
        text = template(None, "This template names 2 of the 4 OASB-2 controls:", TH_ROW)
        text += "\n## Notes\n\n| SOUL-CB-001 | not part of the summary |\n"
        self.assertEqual(self.check(text), [])


class Templates(unittest.TestCase):
    """The files under templates/, held to controls.json and the matrix of specification.md."""

    @classmethod
    def setUpClass(cls):
        cls.controls = control_ids()
        cls.applicable = applicable_controls(SPECIFICATION.read_text(encoding="utf-8"))
        cls.templates = sorted(TEMPLATES.glob("*.md"))

    def test_matrix_gives_every_control_of_controls_json_to_the_multi_agent_tier(self):
        self.assertEqual(len(self.controls), len(set(self.controls)))
        self.assertEqual(self.applicable["MULTI-AGENT"], set(self.controls))
        for tier in TIERS:
            self.assertLessEqual(self.applicable[tier], set(self.controls), tier)
            self.assertTrue(self.applicable[tier], tier)

    def test_each_template_states_its_tier_in_its_header_block(self):
        tiers = {}
        for path in self.templates:
            tiers[path.name] = TEMPLATE_TIER.findall(path.read_text(encoding="utf-8"))
        self.assertEqual(tiers, {"basic.md": ["BASIC"], "tool-using.md": ["TOOL-USING"], "agentic.md": ["AGENTIC"],
                                 "multi-agent.md": ["MULTI-AGENT"]})

    def test_counts_and_ids_each_template_states_hold(self):
        self.assertTrue(self.templates)
        found = []
        for path in self.templates:
            found += findings(path.relative_to(ROOT).as_posix(), path.read_text(encoding="utf-8"),
                              set(self.controls), self.applicable)
        self.assertEqual(found, [], "\n" + "\n".join(found))

    def test_multi_agent_template_has_a_summary_that_names_controls(self):
        lines = (TEMPLATES / "multi-agent.md").read_text(encoding="utf-8").splitlines()
        summary = summary_lines(lines)
        self.assertIsNotNone(summary)
        named = {control for _, line in summary if line.startswith("|") for control in CONTROL_ID.findall(line)}
        self.assertTrue(named)
        self.assertLessEqual(named, set(self.controls))


if __name__ == "__main__":
    unittest.main()
