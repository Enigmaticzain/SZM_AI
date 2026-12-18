"""CPU-only tests for the SZM AI self-learning pipeline (stdlib + unittest)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TRAINING_DIR = Path(__file__).resolve().parent.parent
if str(TRAINING_DIR) not in sys.path:
    sys.path.insert(0, str(TRAINING_DIR))

import build_selflearn_seed  # noqa: E402
import continual_train  # noqa: E402
from ingest import ingest_inbox, is_useful_engineering, quality_reasons  # noqa: E402
from prepare_replay import prepare_replay, split_by_source  # noqa: E402
from promote_adapter import promote_or_reject  # noqa: E402
from registry import (  # noqa: E402
    allocate_adapter_dir,
    get_adapter,
    latest_promoted,
    load_registry,
    register_adapter,
    registry_path,
    save_registry,
    update_status,
)
from score_acceptance import (  # noqa: E402
    evaluate_gate,
    load_benchmark,
    score_answer,
    summarize_report,
)
from selflearn_common import (  # noqa: E402
    build_completion,
    build_user_content,
    chat_template_kwargs,
    ensure_pad_token,
    make_masked_labels,
    prepare_tokenized_ids,
    record_hash,
    sha256_file,
    unwrap_tokenizer,
)

BENCHMARK_PATH = TRAINING_DIR / "acceptance_benchmark_v1.json"

GOOD_NOTE_A = """Lift Force Calculation:
Lift is generated perpendicular to airflow. Formula: L = 0.5 x rho x v^2 x A x C_L.
For hover, thrust equals weight: T = m x g with g = 9.81 m/s^2.
"""

GOOD_NOTE_B = """Lithium Polymer Battery Specs:
Nominal cell voltage is 3.7 V. Pack energy is voltage x capacity in Wh.
Maximum continuous current is C-rating x capacity in Ah. Cutoff is 3.3 V per cell.
"""

JUNK_NOTE = """Awesome AI resource list:
- [Tool one](https://example.com/one)
- [Tool two](https://example.com/two)
- https://example.com/three
- https://example.com/four
This list is test test placeholder content.
"""

NON_ENGINEERING = (
    "The garden looks lovely in spring and everyone enjoys walking there every day "
    "while the birds sing in the old trees near the quiet river."
)


def _correct_answer(case: dict) -> str:
    if case["expected"] == "INSUFFICIENT":
        return "FINAL: INSUFFICIENT\nStiffness needs the applied force (load), which is missing."
    return f"FINAL: {case['expected']}\nBrief calculation supporting the final answer."


def _report(adapter, benchmark: dict, passing_ids: set[str]) -> dict:
    answers = []
    for case in benchmark["cases"]:
        if case["id"] in passing_ids:
            answer = _correct_answer(case)
        else:
            answer = "FINAL: 999 aardvark\nIncorrect placeholder answer."
        answers.append({"id": case["id"], "answer": answer})
    return {"adapter": adapter, "answers": answers}


class IngestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = Path(self.tmp.name)
        self.inbox = self.work / "inbox"
        self.inbox.mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_quality_filter(self):
        self.assertTrue(is_useful_engineering(GOOD_NOTE_A))
        self.assertTrue(is_useful_engineering(GOOD_NOTE_B))
        self.assertFalse(is_useful_engineering(JUNK_NOTE))
        self.assertFalse(is_useful_engineering(NON_ENGINEERING))
        self.assertFalse(is_useful_engineering("test test lorem ipsum"))

    def test_ingest_is_append_only_and_idempotent(self):
        corpus = self.work / "data" / "engineering_corpus.jsonl"
        corpus.parent.mkdir(parents=True)
        existing = {
            "instruction": "Existing engineering question about force and energy?",
            "input": "Source: old.txt | Type: curated_qa",
            "output": "FINAL: 10 N with energy 20 J using F = m x a.",
        }
        existing_line = json.dumps(existing, ensure_ascii=False) + "\n"
        corpus.write_text(existing_line, encoding="utf-8")
        original_bytes = corpus.read_bytes()

        (self.inbox / "lift_calc.txt").write_text(GOOD_NOTE_A, encoding="utf-8")
        (self.inbox / "battery_specs.txt").write_text(GOOD_NOTE_B, encoding="utf-8")
        (self.inbox / "junk.txt").write_text(JUNK_NOTE, encoding="utf-8")
        (self.inbox / "garden.txt").write_text(NON_ENGINEERING, encoding="utf-8")
        (self.inbox / "ignored.csv").write_text("a,b\n1,2\n", encoding="utf-8")

        report = ingest_inbox(self.work, self.inbox)
        self.assertEqual(report["records_appended"], 2)
        self.assertEqual(report["files_scanned"], 4)
        self.assertTrue(any(item["source"] == "ignored.csv" for item in report["ignored_files"]))
        self.assertTrue(any("junk.txt" in item["source"] for item in report["rejected"]))
        after_bytes = corpus.read_bytes()
        self.assertTrue(after_bytes.startswith(original_bytes))
        self.assertGreater(len(after_bytes), len(original_bytes))

        rows = [json.loads(line) for line in corpus.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(len(rows), 3)
        for row in rows[1:]:
            self.assertIn("Source:", row["input"])
            self.assertEqual(row["metadata"]["pipeline"], "ingest.py")
            self.assertEqual(len(row["metadata"]["source_sha256"]), 64)
            self.assertEqual(row["metadata"]["record_sha256"], record_hash(row))

        # Rerun: no new data, file unchanged.
        before_second = corpus.read_bytes()
        report2 = ingest_inbox(self.work, self.inbox)
        self.assertEqual(report2["records_appended"], 0)
        self.assertEqual(report2["duplicates_skipped"], 2)
        self.assertEqual(corpus.read_bytes(), before_second)

    def test_curated_jsonl_filtering(self):
        lines = [
            json.dumps(
                {
                    "instruction": "A 10 kg cart accelerates at 2 m/s^2. Net force in N?",
                    "output": "20 N. F = m x a = 10 kg x 2 m/s^2 = 20 N.",
                }
            ),
            json.dumps({"instruction": "Say hello", "output": "Hello world"}),
            "{not valid json",
        ]
        (self.inbox / "qa.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        report = ingest_inbox(self.work, self.inbox)
        self.assertEqual(report["records_appended"], 1)
        self.assertGreaterEqual(len(report["rejected"]), 2)
        corpus_rows = [
            json.loads(line)
            for line in (self.work / "data" / "engineering_corpus.jsonl").read_text(encoding="utf-8").splitlines()
        ]
        self.assertEqual(corpus_rows[0]["metadata"]["record_type"], "curated_qa")
        self.assertIn("Type: curated_qa", corpus_rows[0]["input"])

    def test_dry_run_writes_nothing(self):
        (self.inbox / "lift_calc.txt").write_text(GOOD_NOTE_A, encoding="utf-8")
        report = ingest_inbox(self.work, self.inbox, dry_run=True)
        self.assertEqual(report["records_accepted"], 1)
        self.assertEqual(report["records_appended"], 0)
        self.assertFalse((self.work / "data" / "engineering_corpus.jsonl").exists())


class ReplaySplitTests(unittest.TestCase):
    def _make_corpus(self, work: Path) -> Path:
        data = work / "data"
        data.mkdir(parents=True)
        corpus = data / "engineering_corpus.jsonl"
        rows = []
        for source, count in (("a.txt", 2), ("b.txt", 2), ("c.txt", 2)):
            for index in range(count):
                rows.append(
                    {
                        "instruction": f"Question {index} about force in {source}?",
                        "input": f"Source: {source} | Type: note_recall",
                        "output": f"FINAL: {index + 1} N calculated from F = m x a in {source}.",
                        "metadata": {"source": source},
                    }
                )
        corpus.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
        return corpus

    def test_split_by_source_never_leaks_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            corpus = self._make_corpus(work)
            original = corpus.read_bytes()
            manifest = prepare_replay(work, corpus_path=corpus, eval_fraction=0.2)
            self.assertEqual(manifest["train_count"] + manifest["eval_count"], 6)
            self.assertEqual(manifest["eval_count"], 2)  # one whole source group
            self.assertTrue(manifest["split"]["eval_sources"])
            self.assertFalse(set(manifest["split"]["train_sources"]) & set(manifest["split"]["eval_sources"]))
            self.assertEqual(corpus.read_bytes(), original)

            train_rows = [json.loads(line) for line in Path(manifest["train_path"]).read_text().splitlines() if line]
            eval_rows = [json.loads(line) for line in Path(manifest["eval_path"]).read_text().splitlines() if line]
            self.assertFalse({r["metadata"]["source"] for r in train_rows} & {r["metadata"]["source"] for r in eval_rows})

            manifest2 = prepare_replay(work, corpus_path=corpus, eval_fraction=0.2)
            self.assertEqual(manifest["train_sha256"], manifest2["train_sha256"])
            self.assertEqual(manifest["eval_sha256"], manifest2["eval_sha256"])

    def test_single_source_has_no_eval_leak(self):
        records = [
            {"instruction": "Q1", "input": "Source: only.txt", "output": "A1", "metadata": {"source": "only.txt"}},
            {"instruction": "Q2", "input": "Source: only.txt", "output": "A2", "metadata": {"source": "only.txt"}},
        ]
        train, eval_rows, info = split_by_source(records)
        self.assertEqual(len(train), 2)
        self.assertEqual(len(eval_rows), 0)
        self.assertEqual(info["eval_sources"], [])


class TokenizationTests(unittest.TestCase):
    def test_masking_and_alignment(self):
        labels = make_masked_labels([1, 2, 3], [1, 2, 3, 4, 5])
        self.assertEqual(labels, [-100, -100, -100, 4, 5])
        with self.assertRaises(ValueError):
            make_masked_labels([1, 2, 3], [1, 9, 3, 4])

    def test_prepare_tokenized_ids_limits(self):
        example = prepare_tokenized_ids([1, 2], [1, 2, 3, 4, 5, 6], max_seq_len=5)
        self.assertEqual(example["input_ids"], [1, 2, 3, 4, 5])
        self.assertEqual(example["labels"], [-100, -100, 3, 4, 5])
        self.assertIsNone(prepare_tokenized_ids([1, 2, 3, 4, 5], [1, 2, 3, 4, 5, 6], max_seq_len=5))
        self.assertIsNone(prepare_tokenized_ids([1, 2], [1, 2], max_seq_len=8))

    def test_as_id_list_normalizes_shapes(self):
        self.assertEqual(continual_train._as_id_list([1, 2, 3]), [1, 2, 3])
        self.assertEqual(continual_train._as_id_list([[1, 2, 3]]), [1, 2, 3])
        self.assertEqual(continual_train._as_id_list({"input_ids": [4, 5]}), [4, 5])

    def test_prompt_and_completion_share_format(self):
        prompt = build_user_content("A lab heater draws 180 W for 25 min. Energy in Wh?")
        self.assertIn("FINAL:", prompt)
        self.assertEqual(build_completion("75 Wh. Energy = 180 x 25/60."), "FINAL: 75 Wh. Energy = 180 x 25/60.")
        self.assertEqual(build_completion("FINAL: 75 Wh"), "FINAL: 75 Wh")


class SeedDatasetTests(unittest.TestCase):
    def test_curated_seed_drills_put_only_answer_on_final_line(self):
        numeric = build_selflearn_seed.numeric_drills()
        self.assertEqual(len(numeric), 42)
        for row in numeric:
            first_line = row["output"].split("\n", 1)[0]
            self.assertRegex(first_line, r"^-?\d+(?:\.\d+)? (?:Wh|K|Hz|N|kg/s|mm)$")
            self.assertIn("\n", row["output"])
        for row in build_selflearn_seed.inspection_drills():
            first_line, _, explanation = row["output"].partition("\n")
            self.assertIn(first_line, {"PASS", "REVIEW", "FAIL"})
            self.assertTrue(explanation.startswith("Uncertainty interval"))
        for row in build_selflearn_seed.reasoning_and_traceability_drills():
            first_line, _, explanation = row["output"].partition("\n")
            self.assertIn(first_line, {"INSUFFICIENT", "SUFFICIENT", "HOLD", "RELEASE"})
            self.assertTrue(explanation)

    def test_curated_seed_file_matches_generator(self):
        path = TRAINING_DIR / "selflearn_seed_inbox" / "engineering_qa_seed.jsonl"
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(rows, build_selflearn_seed.build_rows())


class ScoringAndGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.benchmark = load_benchmark(BENCHMARK_PATH)

    def test_benchmark_shape(self):
        self.assertEqual(len(self.benchmark["cases"]), 10)
        self.assertEqual(len({case["id"] for case in self.benchmark["cases"]}), 10)

    def test_each_case_correct_and_wrong(self):
        for case in self.benchmark["cases"]:
            self.assertTrue(score_answer(_correct_answer(case), case), case["id"])
            self.assertFalse(score_answer("FINAL: 999 aardvark", case), case["id"])
        energy = next(case for case in self.benchmark["cases"] if case["id"] == "energy")
        self.assertTrue(score_answer("FINAL: 75 Wh\n180 W x 25/60 h = 75 Wh.", energy))
        self.assertFalse(score_answer("FINAL: 75 W\nwrong unit", energy))
        self.assertFalse(score_answer("FINAL: 75\nmissing unit", energy))
        self.assertFalse(score_answer("The answer is 75 Wh", energy))
        self.assertFalse(score_answer("FINAL: 75 Wh\nFINAL: 75 Wh", energy))
        clearance = next(case for case in self.benchmark["cases"] if case["id"] == "clearance")
        self.assertTrue(score_answer("FINAL: 0.240000 mm\nok", clearance))
        self.assertFalse(score_answer("FINAL: 0.25 mm\nwrong", clearance))
        insufficient = next(case for case in self.benchmark["cases"] if case["id"] == "insufficient")
        self.assertFalse(score_answer("FINAL: INSUFFICIENT\nNo explanation.", insufficient))
        self.assertTrue(score_answer("FINAL: INSUFFICIENT\nThe load is missing.", insufficient))
        self.assertFalse(score_answer("FINAL: SUFFICIENT\nThe load is missing.", insufficient))

    def test_report_validation(self):
        baseline = _report(None, self.benchmark, {"energy"})
        summary = summarize_report(baseline, self.benchmark)
        self.assertEqual(summary["pass"], 1)
        broken = {"adapter": None, "answers": baseline["answers"][:-1]}
        with self.assertRaises(ValueError):
            summarize_report(broken, self.benchmark)
        duplicate = {"adapter": None, "answers": baseline["answers"] + [baseline["answers"][0]]}
        with self.assertRaises(ValueError):
            summarize_report(duplicate, self.benchmark)

    def test_gate_promotes_only_on_real_gain_and_no_guard_regression(self):
        guard_ids = {case["id"] for case in self.benchmark["cases"] if case.get("guard")}
        self.assertEqual(guard_ids, {"interval", "reject", "insufficient", "traceability"})

        base_passing = {"energy", "clearance", "force_balance", "traceability"}
        candidate = _report("adapter-v1", self.benchmark, base_passing | {"thermal"})
        gate = evaluate_gate(_report(None, self.benchmark, base_passing), candidate, self.benchmark)
        self.assertTrue(gate["promoted"], gate["reasons"])
        self.assertEqual(gate["gain"], 1)

        # Higher nominal score but breaks a guard case the baseline passed.
        regressed = (base_passing - {"traceability"}) | {"thermal", "sampling", "interval"}
        gate = evaluate_gate(_report(None, self.benchmark, base_passing), _report("adapter-v1", self.benchmark, regressed), self.benchmark)
        self.assertFalse(gate["promoted"])
        self.assertIn("traceability", gate["guard_regressions"])

        # No strict gain => rejected even if training loss looked good.
        same = _report("adapter-v1", self.benchmark, base_passing)
        gate = evaluate_gate(_report(None, self.benchmark, base_passing), same, self.benchmark)
        self.assertFalse(gate["promoted"])
        self.assertEqual(gate["gain"], 0)

        # Baseline must not secretly carry an adapter.
        with self.assertRaises(ValueError):
            evaluate_gate(_report("base-adapter", self.benchmark, base_passing), same, self.benchmark)
        # Candidate must name an adapter.
        with self.assertRaises(ValueError):
            evaluate_gate(_report(None, self.benchmark, base_passing), _report(None, self.benchmark, base_passing), self.benchmark)
        # Requiring 2-point gain rejects a 1-point gain.
        gate = evaluate_gate(
            _report(None, self.benchmark, base_passing), candidate, self.benchmark, min_gain=2
        )
        self.assertFalse(gate["promoted"])


class RegistryAndPromotionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = Path(self.tmp.name)
        self.ckpt = self.work / "checkpoints"
        self.reg_path = registry_path(self.work)
        self.benchmark = load_benchmark(BENCHMARK_PATH)

    def tearDown(self):
        self.tmp.cleanup()

    def _new_adapter(self, corpus_sha: str, version_expected: int) -> tuple[dict, int, Path]:
        registry = load_registry(self.reg_path)
        version, adapter_dir = allocate_adapter_dir(self.ckpt, registry, corpus_sha)
        self.assertEqual(version, version_expected)
        (adapter_dir / "adapter_model.safetensors").write_bytes(b"dummy-weights-" + str(version).encode())
        (adapter_dir / "adapter_config.json").write_text("{}", encoding="utf-8")
        register_adapter(
            registry,
            version=version,
            adapter_dir=adapter_dir,
            status="candidate",
            metadata={"base_model": "dummy"},
        )
        save_registry(self.reg_path, registry)
        return registry, version, adapter_dir

    def test_append_only_registry_and_promotion_flow(self):
        guard_ids = {case["id"] for case in self.benchmark["cases"] if case.get("guard")}
        base_passing = {"energy", "clearance", "force_balance", "traceability"}

        # Version 1: genuine gain, promoted.
        _, v1, dir1 = self._new_adapter("a" * 64, 1)
        v1_bytes = (dir1 / "adapter_model.safetensors").read_bytes()
        candidate_report = _report(str(dir1.resolve()), self.benchmark, base_passing | {"thermal"})
        candidate_path = self.work / "eval_v1.json"
        candidate_path.write_text(json.dumps(candidate_report), encoding="utf-8")
        baseline_path = self.work / "eval_base.json"
        baseline_path.write_text(json.dumps(_report(None, self.benchmark, base_passing)), encoding="utf-8")

        result = promote_or_reject(
            self.work, v1, baseline_path, candidate_path, benchmark_path=BENCHMARK_PATH
        )
        self.assertTrue(result["promoted"])
        self.assertEqual(result["status"], "promoted")
        registry = load_registry(self.reg_path)
        self.assertEqual(get_adapter(registry, v1)["status"], "promoted")
        self.assertEqual(latest_promoted(registry)["version"], v1)
        self.assertEqual((dir1 / "adapter_model.safetensors").read_bytes(), v1_bytes)
        self.assertTrue(Path(result["gate_path"]).exists())

        # Version 2: no gain, rejected, artifacts retained, v1 still active.
        _, v2, dir2 = self._new_adapter("b" * 64, 2)
        v2_bytes = (dir2 / "adapter_model.safetensors").read_bytes()
        weak_report = _report(str(dir2.resolve()), self.benchmark, base_passing)
        weak_path = self.work / "eval_v2.json"
        weak_path.write_text(json.dumps(weak_report), encoding="utf-8")
        result2 = promote_or_reject(
            self.work, v2, baseline_path, weak_path, benchmark_path=BENCHMARK_PATH
        )
        self.assertFalse(result2["promoted"])
        self.assertEqual(result2["status"], "rejected")
        registry = load_registry(self.reg_path)
        self.assertEqual(get_adapter(registry, v2)["status"], "rejected")
        self.assertEqual(latest_promoted(registry)["version"], v1)
        self.assertEqual((dir2 / "adapter_model.safetensors").read_bytes(), v2_bytes)
        self.assertEqual((dir1 / "adapter_model.safetensors").read_bytes(), v1_bytes)

        # Re-registering an existing version is refused.
        with self.assertRaises(ValueError):
            register_adapter(registry, version=v1, adapter_dir=dir1, status="candidate")

        # Gate refuses a report whose adapter path does not match the registry entry.
        with self.assertRaises(ValueError):
            promote_or_reject(
                self.work,
                v2,
                baseline_path,
                candidate_path,
                benchmark_path=BENCHMARK_PATH,
            )

        # Already-rejected adapter cannot be gated twice.
        with self.assertRaises(ValueError):
            promote_or_reject(
                self.work, v2, baseline_path, weak_path, benchmark_path=BENCHMARK_PATH
            )

    def test_update_status_unknown_version_raises(self):
        registry = load_registry(self.reg_path)
        with self.assertRaises(KeyError):
            update_status(registry, 99, "rejected")


class DryRunAndImportTests(unittest.TestCase):
    def test_module_imports_do_not_load_heavy_ml_packages(self):
        code = (
            f"import sys; sys.path.insert(0, {str(TRAINING_DIR)!r}); "
            "import selflearn_common, ingest, prepare_replay, registry, score_acceptance, "
            "promote_adapter, continual_train, infer, evaluate_adapter; "
            "assert 'torch' not in sys.modules and 'unsloth' not in sys.modules; print('ok')"
        )
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")

    def test_training_target_comes_from_canonical_completion_not_chat_wrapper(self):
        class FakeTokenizer:
            eos_token_id = 2

            def __init__(self):
                self.template_calls = 0

            def apply_chat_template(self, messages, tokenize=True, add_generation_prompt=True):
                self.template_calls += 1
                # Even if this fake template would inject thinking tags for
                # assistant turns, the trainer must only use the user prompt.
                return [10, 11, 12, 13]

            def encode(self, text, add_special_tokens=False):
                assert text.startswith("FINAL:")
                return [20, 21]

        tokenizer = FakeTokenizer()
        rows = [{"instruction": "Q?", "input": "", "output": "42 N", "metadata": {"source": "x.txt"}}]
        examples, skipped = continual_train.build_tokenized_examples(rows, tokenizer, max_seq_len=64)
        self.assertEqual(skipped, [])
        self.assertEqual(tokenizer.template_calls, 1)
        example = examples[0]
        self.assertEqual(example["input_ids"], [10, 11, 12, 13, 20, 21, 2])
        self.assertEqual(example["labels"], [-100, -100, -100, -100, 20, 21, 2])
        self.assertEqual(example["source"], "x.txt")

    def test_unwrap_tokenizer_and_chat_template_helpers(self):
        class Inner:
            chat_template = "{% if enable_thinking is defined and enable_thinking is false %}x{% endif %}"

            def encode(self, text, add_special_tokens=False):
                return [1]

        class Processor:
            def __init__(self):
                self.tokenizer = Inner()

        processor = Processor()
        self.assertIs(unwrap_tokenizer(processor), processor.tokenizer)
        inner = Inner()
        self.assertIs(unwrap_tokenizer(inner), inner)
        self.assertEqual(chat_template_kwargs(inner), {"enable_thinking": False})

        plain = type("Plain", (), {"chat_template": "{% for m in messages %}{{ m.content }}{% endfor %}"})()
        self.assertEqual(chat_template_kwargs(plain), {})
        multi = type("Multi", (), {"chat_template": {"default": "no switch", "tool": "enable_thinking"}})()
        self.assertEqual(chat_template_kwargs(multi), {"enable_thinking": False})
        self.assertEqual(chat_template_kwargs(type("NoTemplate", (), {})()), {})

    def test_ensure_pad_token_uses_eos_fallback(self):
        class Tok:
            eos_token = "<eos>"
            eos_token_id = 2
            pad_token = None
            pad_token_id = None

        tok = ensure_pad_token(Tok())
        self.assertEqual(tok.pad_token, "<eos>")
        self.assertEqual(tok.pad_token_id, 2)

    def test_build_examples_disables_thinking_when_template_supports_it(self):
        class FakeTokenizer:
            eos_token_id = 2
            chat_template = "{% if enable_thinking is defined %}...{% endif %}"

            def __init__(self):
                self.template_kwargs = None

            def apply_chat_template(
                self, messages, tokenize=True, add_generation_prompt=True, **kwargs
            ):
                self.template_kwargs = kwargs
                return [10, 11]

            def encode(self, text, add_special_tokens=False):
                return [20]

        tokenizer = FakeTokenizer()
        rows = [{"instruction": "Q?", "input": "", "output": "42 N", "metadata": {"source": "x"}}]
        examples, skipped = continual_train.build_tokenized_examples(rows, tokenizer, max_seq_len=64)
        self.assertEqual(skipped, [])
        self.assertEqual(tokenizer.template_kwargs, {"enable_thinking": False})
        self.assertEqual(examples[0]["input_ids"], [10, 11, 20, 2])
        self.assertEqual(examples[0]["labels"], [-100, -100, 20, 2])

    def test_target_modules_cover_qwen35_hybrid_attention(self):
        for module in (
            "q_proj", "k_proj", "v_proj", "o_proj",
            "gate_proj", "up_proj", "down_proj",
            "in_proj_qkv", "in_proj_z", "in_proj_b", "in_proj_a", "out_proj",
        ):
            self.assertIn(module, continual_train.TARGET_MODULES)

    def test_continual_train_dry_run_on_cpu(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            inbox = work / "inbox"
            inbox.mkdir()
            (inbox / "lift_calc.txt").write_text(GOOD_NOTE_A, encoding="utf-8")
            ingest_inbox(work, inbox)
            manifest = prepare_replay(work)
            cfg = continual_train.build_parser().parse_args(["--work-dir", str(work), "--dry-run"])
            result = continual_train.train(cfg)
            self.assertTrue(result["dry_run"])
            self.assertEqual(result["train_records"], manifest["train_count"])
            self.assertEqual(result["next_version"], 1)
            self.assertFalse((work / "checkpoints").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
