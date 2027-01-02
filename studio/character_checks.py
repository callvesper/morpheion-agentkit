"""Two fixed, local test suites. No discovery of user files or saved projects."""
from time import perf_counter
import unittest

from morpheion_core.json_io import RawReport


QUICK = (
    'contour_fixture_test', 'contour_fit_test.Contour', 'contour_guard_test',
    'contour_budget_test', 'contour_bands_test',
    'brush_form_test.MaterialForm', 'brush_profile_test',
    'character_contour_test', 'character_observations_test', 'character_image_test',
    'character_projection_test', 'character_eye_test', 'character_mouth_test',
    'character_body_test', 'character_arm_test.ArmSections', 'character_view_test', 'projection_check_test.Samples',
    'projection_report_test', 'projection_capture_test.Camera',
)
COLD = ('contour_fit_test.ColdContour', 'character_arm_test.ColdArm', 'character_integration_test',
        'character_sculpt_test', 'brush_form_test.SculptWorkflow',
        'projection_capture_test.ProjectionCapture', 'projection_check_test.Delivery')


def run(*, live):
    # Only emit known case identifiers. Tracebacks may contain paths or source data.
    checks = []
    for name in COLD if live else QUICK:
        start = perf_counter()
        result = unittest.TestResult()
        unittest.TestLoader().loadTestsFromName(name).run(result)
        issues = [test.id() for test, _ in result.errors + result.failures + result.skipped]
        issues.extend(test.id() for test in result.unexpectedSuccesses)
        checks.append(dict(suite=name, tests=result.testsRun, elapsed_ms=round(1000*(perf_counter()-start)),
                           passed=result.testsRun > 0 and not issues, incomplete_or_failed=issues))
    ok = all(row['passed'] for row in checks)
    return RawReport(dict(scope='synthetic_only', independent_acceptance=False,
                          mode='cold' if live else 'quick', passed=ok, checks=checks,
                          tests=sum(row['tests'] for row in checks))), 0 if ok else 2
