"""Keep the existing label-verification regressions in the harness command."""


def load_tests(loader, tests, pattern):
    return loader.loadTestsFromName("scripts.test_verify_labels")
