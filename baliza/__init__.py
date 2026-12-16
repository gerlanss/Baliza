"""Local architecture verifier."""

__version__ = "1.5.0"

# Keep the installed runtime, bundles and the exact Git exemption in sync.
RUNTIME_033 = ("__init__.py", "__main__.py", "git_scope.py", "manifest.py", "rules.py",
               "import_forms.py", "hook_runtime.py", "install.py")
RUNTIME_042 = RUNTIME_033 + ("test_gate.py",)
RUNTIME_050 = RUNTIME_042 + ("concentration.py", "explain.py", "modules.py")
RUNTIME_060 = RUNTIME_050 + ("symbols.py", "index.py", "similarity.py", "health.py")
RUNTIME_070 = RUNTIME_060 + ("impact.py", "performance.py", "gaps.py", "memory.py")
RUNTIME_PREVIEW1 = RUNTIME_070 + ("languages.py", "frameworks.py", "portable.py", "portable_cli.py")
RUNTIME_PREVIEW2 = RUNTIME_PREVIEW1 + ("limits.py", "integration.py", "project_map.py",
                                      "code_docs.py", "refactor.py", "validation.py")
RUNTIME_PREVIEW3 = RUNTIME_PREVIEW2 + ("preference.py",)
RUNTIME_090 = RUNTIME_PREVIEW3 + ("organization.py", "responsibilities.py", "review.py", "map_sync.py")
RUNTIME_100 = RUNTIME_090 + ("structure.py", "debt.py", "flow.py", "scenarios.py", "evidence.py",
                               "mutation.py", "trial_copy.py", "advice.py")
RUNTIME_101 = RUNTIME_100 + ("stock.py",)
RUNTIME_102 = RUNTIME_101 + ("maintenance.py", "source_links.py", "web_notes.py",
                               "link_note.py", "note_sync.py", "note_refs.py")
RUNTIME_103 = RUNTIME_102 + ("folders.py", "organize.py", "move_python.py", "move_web.py", "move_notes.py")
RUNTIME_104 = RUNTIME_103 + ("placement.py",)
RUNTIME_105 = RUNTIME_104
RUNTIME_106 = RUNTIME_105 + ("bounds.py",)
RUNTIME_130 = RUNTIME_106 + ("onboarding.py",)
RUNTIME_135 = RUNTIME_130 + ("ignore.py",)
RUNTIME_140 = RUNTIME_135
RUNTIME_FILES = RUNTIME_140 + ("decisions.py", "assumptions.py", "planning.py", "relations.py", "risk.py")
