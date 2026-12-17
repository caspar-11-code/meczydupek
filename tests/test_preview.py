from datetime import date, datetime

import scripts.preview as preview


def test_launch_lists_follow_live_from(service):
    # bez live_from: pierwszy dzień roboczy podglądu (jak po /mdk-tryb live); 05/12/2026 to sobota
    assert preview.launch_plan(service, date(2026, 12, 5))[:2] == (date(2026, 12, 7), False)

    service.cfg.live_from = datetime(2026, 12, 5, 8, 30)  # sobota → poniedziałek
    day, shadow, note = preview.launch_plan(service, date(2026, 12, 1))
    assert (day, shadow) == (date(2026, 12, 7), True)
    assert "live_from 05/12/2026 08:30" in note

    service.cfg.live_from = datetime(2026, 12, 3, 19, 0)  # po godzinach pracy → następny dzień roboczy
    assert preview.launch_plan(service, date(2026, 12, 1))[0] == date(2026, 12, 4)

    day, shadow, note = preview.launch_plan(service, date(2026, 12, 8))  # start już był
    assert (day, shadow) == (None, False) and "już wysłane" in note
