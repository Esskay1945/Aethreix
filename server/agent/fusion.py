"""Descriptive evidence-quality heuristic. Scores have no probability interpretation."""


def calculate_calibrated_confidence(optical_result, sar_result, change_result):
    checks = [("optical pixel measurements", optical_result.get("data_quality") == "real_multispectral")]
    if change_result is not None:
        coverage = change_result.get("metrics", {}).get("valid_coverage_percentage") or 0
        checks.append(("two-date pixel measurements", change_result.get("status") == "success"))
        checks.append(("joint coverage of at least half the AOI", coverage >= 50))
    if sar_result is not None:
        checks.append(("SAR measurement", sar_result.get("status") == "success"))
        verdict = sar_result.get("structural_verification", "")
        checks.append(("SAR agreement", verdict.startswith(("CONFIRMED", "CONSISTENT"))))
    score = round(100 * sum(bool(ok) for _, ok in checks) / len(checks), 1)
    missing = [name for name, ok in checks if not ok]
    abstain = score < 55 or (change_result is not None and not all(ok for _, ok in checks[1:3]))
    reason = "Missing or inconclusive: " + ", ".join(missing) if missing else "All requested evidence checks passed."
    return score, abstain, reason
