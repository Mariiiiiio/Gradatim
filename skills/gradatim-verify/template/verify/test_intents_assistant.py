"""Intent and code extraction tables, English and Traditional Chinese, for this project's domain."""
from django.test import SimpleTestCase

from assistant.intents import Intent, build_lexicon, parse
from core.domain import parse as parse_domain
from core.registry import get_domain

W, S, P, I, R, C = (Intent.WRITE, Intent.SEARCH, Intent.PATH, Intent.IMPACT, Intent.RELATIONSHIP,
                    Intent.CHANGE_LOG)

READS = [
    ("upstream of {a}", P, "a"), ("Where does {a} come from?", P, "a"), ("trace {a}", P, "a"),
    ("impact of {a}", I, "a"), ("what breaks if {a} fails?", I, "a"), ("downstream of {a}.", I, "a"),
    ("what do {a} and {b} share?", R, "ab"), ("common upstream of {a} and {b}", R, "ab"),
    ("change log of {a}", C, "a"), ("what changed on {a}?", C, "a"), ("show {a}", S, "a"), ("{a}", S, "a"),
    ("{a}的上游", P, "a"), ("{a} 的來源是什麼", P, "a"), ("{a}的下游影響", I, "a"),
    ("如果{a}故障會影響哪些", I, "a"), ("{a}和{b}的共同上游", R, "ab"), ("{a}與{b}有什麼關係？", R, "ab"),
    ("{a}的變更紀錄", C, "a"), ("{a}最近修改紀錄", C, "a"), ("查詢{a}", S, "a"),
]

WRITES = [
    "delete {a}", "remove {a} from {b}", "add a node {a}", "update {a} status", "import the sheet",
    "rename {a} to {b}", "change {a} to {b}", "delete the upstream of {a}", "please DROP {a}",
    "刪除{a}", "新增節點{a}", "把{a}改成{b}", "匯入資料", "更新{a}的屬性", "移除{a}和{b}的連結", "還原上一次變更",
]


class IntentTableTest(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.dom = get_domain()
        cls.lex = build_lexicon(cls.dom)
        top, leaf = sorted(cls.dom.categories, key=lambda c: c.level)[0], cls.dom.categories[-1]
        synth_a, synth_b = f"{top.key[:3].upper()}001", f"{leaf.key[:3].upper()}002"
        cls.code_pairs = [
            (synth_a, synth_b),
            (cls.dom.compose_id(synth_a, "Z1", top.key), cls.dom.compose_id(synth_b, "Z2", leaf.key)),
            ("ABC-1", "ABC-10"), ("a.b_c-9", "9LIVES"), ("pay-api.v2", "X_1"),
        ]

    def test_read_questions_pick_the_intent_and_exact_codes(self):
        for a, b in self.code_pairs:
            for template, intent, wanted in READS:
                q = template.format(a=a, b=b)
                with self.subTest(q=q):
                    p = parse(q, self.lex)
                    self.assertEqual(p.intent, intent)
                    self.assertEqual([t.text for t in p.codes], [{"a": a, "b": b}[k] for k in wanted])

    def test_write_questions_are_refused_in_both_languages(self):
        for a, b in self.code_pairs:
            for template in WRITES:
                q = template.format(a=a, b=b)
                with self.subTest(q=q):
                    self.assertEqual(parse(q, self.lex).intent, W)

    def test_read_phrases_containing_a_write_word_are_not_refused(self):
        for q in ["recent changes", "change history of ABC-1", "最近修改紀錄", "ABC-1 的變更記錄", "更新紀錄",
                  "what was deleted?", "ABC-1 被刪除了嗎"]:
            with self.subTest(q=q):
                self.assertEqual(parse(q, self.lex).intent, C)

    def test_chinese_next_to_a_code_never_sticks_to_it(self):
        for q, code in [("ABC-1的上游", "ABC-1"), ("請問ABC-1。", "ABC-1"), ("「a.b_c-9」的下游", "a.b_c-9"),
                        ("ＡＢＣ－１的上游", "ABC-1"), ("9LIVES和X_1之間", "9LIVES")]:
            with self.subTest(q=q):
                self.assertEqual(parse(q, self.lex).codes[0].text, code)

    def test_category_words_from_labels_and_synonyms(self):
        for c in self.dom.categories:
            words = [c.label["en"], c.label["en"] + "s", c.label["zh-TW"], *self.dom.synonyms.get(c.key, ())]
            for w in words:
                with self.subTest(category=c.key, word=w):
                    p = parse(f"list all {w}", self.lex)
                    self.assertEqual((p.intent, p.categories, p.codes), (S, (c.key,), ()))

    def test_a_category_word_overrides_an_equal_keyword(self):
        raw = {"schema_version": 1, "name": "t", "title": {"en": "T", "zh-TW": "T"},
               "categories": [{"key": "change", "label": {"en": "Change", "zh-TW": "儲存"}, "level": 1},
                              {"key": "item", "label": {"en": "Item", "zh-TW": "項目"}, "level": 2}],
               "id": {"template": "{code}_{zone}"},
               "sheet": {"zone_column": "Z", "path": [{"column": "A", "category": "change"},
                                                      {"column": "B", "category": "item"}]}}
        lex = build_lexicon(parse_domain(raw))
        for q in ["list all change", "列出所有儲存"]:
            with self.subTest(q=q):
                p = parse(q, lex)
                self.assertEqual((p.intent, p.categories), (S, ("change",)))

    def test_language_follows_the_question(self):
        self.assertEqual(parse("upstream of ABC-1", self.lex).lang, "en")
        self.assertEqual(parse("ABC-1的上游", self.lex).lang, "zh-TW")

    def test_plain_words_are_search_terms_not_codes(self):
        p = parse("find payments", self.lex)
        self.assertEqual((p.intent, p.codes, p.terms), (S, (), ("payments",)))
        self.assertEqual(parse("hello there", self.lex).codes, ())
        self.assertEqual(parse("", self.lex).intent, Intent.UNKNOWN)
