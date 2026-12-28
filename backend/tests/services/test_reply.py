"""An AI is asked for one form, and answers in many. All of them have to be understood."""

import unittest

from backend.services.pipeline.reply import WrittenQuery

SQL = "SELECT region, SUM(revenue) AS revenue FROM sales GROUP BY region ORDER BY revenue DESC"
LABELS = "MEANS: Revenue per region.\nPLAN:\n- add up\n- sort\nDATABASE: Demo shop\nCHART: bars\n"

HABITS = {
    "as asked": f"{LABELS}---SQL---\n{SQL}",
    "a semicolon": f"{LABELS}---SQL---\n{SQL};\n",
    "bold labels": f"**MEANS:** Revenue per region.\n**PLAN:**\n- add up\n- sort\n**DATABASE:** Demo shop\n**CHART:** bars\n---SQL---\n```sql\n{SQL}\n```",
    "bold without the colon": f"**MEANS**: Revenue per region.\n\n**PLAN**:\n- add up\n- sort\n\n**DATABASE**: `Demo shop`\n**CHART**: bars\n\n---SQL---\n```sql\n{SQL};\n```",
    "no divider, but a code block": f"{LABELS}\n```sql\n{SQL}\n```",
    "a label in place of the divider": f"{LABELS}SQL:\n{SQL}",
    "nothing in place of the divider": f"{LABELS}\n{SQL}",
    "everything in one code block": f"```\n{LABELS}---SQL---\n{SQL}\n```",
    "a word at the end": f"{LABELS}---SQL---\n```sql\n{SQL}\n```\n\nThis query adds up the revenue of each region.",
    "small letters": f"{LABELS.lower().replace('revenue per', 'Revenue per').replace('demo', 'Demo')}---sql---\n{SQL}",
    "spaces in the divider": f"{LABELS}--- SQL ---\n{SQL}",
    "headings": f"### MEANS\nRevenue per region.\n### PLAN\n- add up\n- sort\n### DATABASE\nDemo shop\n### CHART\nbars\n### SQL\n```sql\n{SQL}\n```",
}


class TestTheWritersReply(unittest.TestCase):
    def test_every_habit_is_understood(self):
        for name, reply in HABITS.items():
            with self.subTest(name):
                found = WrittenQuery.read(reply)
                self.assertEqual((found.sql, found.meaning, found.plan, found.database, found.chart), (SQL, "Revenue per region.", "- add up\n- sort", "Demo shop", "bars"))

    def test_only_a_query_is_enough(self):
        for reply in (SQL, f"```sql\n{SQL}\n```", f"Here is your query:\n\n```\n{SQL}\n```\nIt adds up the revenue."):
            self.assertEqual(WrittenQuery.read(reply), WrittenQuery(SQL))

    def test_a_query_of_several_parts(self):
        whole = f"WITH totals AS (\n  {SQL}\n)\nSELECT * FROM totals"
        for reply in (whole, f"{LABELS}---SQL---\n{whole}", f"{LABELS}{whole}"):
            self.assertEqual(WrittenQuery.read(reply).sql, whole)

    def test_words_inside_of_a_query_are_no_labels(self):
        sql = "SELECT 'PLAN: x' AS plan,\n  chart\nFROM sales -- SQL\nWHERE database = 'a'"
        self.assertEqual(WrittenQuery.read(f"{LABELS}---SQL---\n{sql}").sql, sql)

    def test_the_meaning_begins_with_the_thing_itself(self):
        """It stands behind the word “Calculated”, so nobody needs to read that a query calculates it."""
        kept = ["Revenue per region.", "This query calculates the revenue per month and returns the three lowest.", "The query language of every visitor.", "This counts the sales of May."]
        for written, shown in {
            "This query calculates the total revenue per region.": "The total revenue per region.",
            "The SQL query shows all sales above 50,000 dollars.": "All sales above 50,000 dollars.",
            "This calculates revenue for Europe and Asia.": "Revenue for Europe and Asia.",
            **{sentence: sentence for sentence in kept},
        }.items():
            with self.subTest(written):
                self.assertEqual(WrittenQuery.read(f"MEANS: {written}\n---SQL---\n{SQL}").meaning, shown)

    def test_what_is_missing_stays_empty(self):
        self.assertEqual(WrittenQuery.read(f"CHART: pie\n---SQL---\n{SQL}"), WrittenQuery(SQL))
        self.assertEqual(WrittenQuery.read(""), WrittenQuery(""))


if __name__ == "__main__":
    unittest.main()
