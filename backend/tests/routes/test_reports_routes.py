from unittest.mock import AsyncMock
import pytest


class TestInventoryReport:
    URL = "/api/reports/inventory"

    def test_super_admin_gets_report(self, client, mock_report_services):
        import app.routes.reports as rep_mod

        rep_mod.report_service.get_inventory_report = AsyncMock(
            return_value={"total_devices": 200, "by_status": {"available": 150}}
        )

        resp = client.get(self.URL)

        assert resp.status_code == 200
        body = resp.json()
        assert body["success"] is True
        assert body["data"]["total_devices"] == 200

    def test_passes_date_params(self, client, mock_report_services):
        import app.routes.reports as rep_mod

        rep_mod.report_service.get_inventory_report = AsyncMock(
            return_value={"total_devices": 0}
        )

        client.get(self.URL, params={"start_date": "2025-01-01", "end_date": "2025-03-31"})

        rep_mod.report_service.get_inventory_report.assert_awaited_once_with(
            "2025-01-01", "2025-03-31"
        )

    def test_operator_returns_403(self, client, set_role):
        set_role("operator")
        resp = client.get(self.URL)
        assert resp.status_code == 403
        assert "Insufficient permissions" in resp.json()["detail"]

    def test_cluster_returns_403(self, client, set_role):
        set_role("cluster")
        resp = client.get(self.URL)
        assert resp.status_code == 403

    def test_unauthenticated_returns_401(self, client, test_app):
        from app.middleware.auth_middleware import get_current_user

        test_app.dependency_overrides.pop(get_current_user, None)
        resp = client.get(self.URL)
        assert resp.status_code == 401

    def test_service_error_returns_500(self, client, mock_report_services):
        import app.routes.reports as rep_mod

        rep_mod.report_service.get_inventory_report = AsyncMock(
            side_effect=RuntimeError("Report service error")
        )

        resp = client.get(self.URL)
        assert resp.status_code == 500
        assert "internal error" in resp.json()["detail"].lower()


class TestDistributionSummaryReport:
    URL = "/api/reports/distribution-summary"

    def test_super_admin_gets_report(self, client, mock_report_services):
        import app.routes.reports as rep_mod

        rep_mod.report_service.get_distribution_summary = AsyncMock(
            return_value={"total_distributions": 50, "pending": 5}
        )

        resp = client.get(self.URL)

        assert resp.status_code == 200
        assert resp.json()["data"]["total_distributions"] == 50

    def test_operator_returns_403(self, client, set_role):
        set_role("operator")
        resp = client.get(self.URL)
        assert resp.status_code == 403


class TestDefectSummaryReport:
    URL = "/api/reports/defect-summary"

    def test_super_admin_gets_report(self, client, mock_report_services):
        import app.routes.reports as rep_mod

        rep_mod.report_service.get_defect_summary = AsyncMock(
            return_value={"total_defects": 25, "resolved": 20}
        )

        resp = client.get(self.URL)

        assert resp.status_code == 200
        assert resp.json()["data"]["total_defects"] == 25

    def test_pdic_staff_gets_report(self, client, set_role, mock_report_services):
        set_role("pdic_staff")

        import app.routes.reports as rep_mod

        rep_mod.report_service.get_defect_summary = AsyncMock(
            return_value={"total_defects": 10}
        )

        resp = client.get(self.URL)
        assert resp.status_code == 200

    def test_operator_returns_403(self, client, set_role):
        set_role("operator")
        resp = client.get(self.URL)
        assert resp.status_code == 403

    def test_cluster_returns_403(self, client, set_role):
        set_role("cluster")
        resp = client.get(self.URL)
        assert resp.status_code == 403
        assert "Insufficient permissions" in resp.json()["detail"]


class TestReturnSummaryReport:
    URL = "/api/reports/return-summary"

    def test_super_admin_gets_report(self, client, mock_report_services):
        import app.routes.reports as rep_mod

        rep_mod.report_service.get_return_summary = AsyncMock(
            return_value={"total_returns": 15}
        )

        resp = client.get(self.URL)

        assert resp.status_code == 200
        assert resp.json()["data"]["total_returns"] == 15

    def test_operator_returns_403(self, client, set_role):
        set_role("operator")
        resp = client.get(self.URL)
        assert resp.status_code == 403


class TestSubDistributionReport:
    URL = "/api/reports/sub-distributions"

    def test_super_admin_gets_report(self, client, mock_report_services):
        import app.routes.reports as rep_mod

        rep_mod.report_service.get_sub_distribution_report = AsyncMock(
            return_value={"sub_distributions": [{"sub_id": 1}]}
        )

        resp = client.get(self.URL)

        assert resp.status_code == 200
        assert resp.json()["data"]["sub_distributions"][0]["sub_id"] == 1

    def test_passes_date_params(self, client, mock_report_services):
        import app.routes.reports as rep_mod

        rep_mod.report_service.get_sub_distribution_report = AsyncMock(
            return_value={"sub_distributions": []}
        )

        client.get(self.URL, params={"start_date": "2025-01-01", "end_date": "2025-03-31"})

        rep_mod.report_service.get_sub_distribution_report.assert_awaited_once_with(
            "2025-01-01", "2025-03-31"
        )

    def test_cluster_returns_403(self, client, set_role):
        set_role("cluster")
        resp = client.get(self.URL)
        assert resp.status_code == 403


class TestClusterReport:
    URL = "/api/reports/clusters"

    def test_super_admin_gets_report(self, client, mock_report_services):
        import app.routes.reports as rep_mod

        rep_mod.report_service._resolve_report_scope = AsyncMock(return_value=None)
        rep_mod.report_service.get_cluster_report = AsyncMock(
            return_value={"clusters": [{"cluster_id": 1}]}
        )

        resp = client.get(self.URL)

        assert resp.status_code == 200
        assert resp.json()["data"]["clusters"][0]["cluster_id"] == 1

    def test_passes_date_params(self, client, mock_report_services):
        import app.routes.reports as rep_mod

        rep_mod.report_service._resolve_report_scope = AsyncMock(return_value=None)
        rep_mod.report_service.get_cluster_report = AsyncMock(
            return_value={"clusters": []}
        )

        client.get(self.URL, params={"start_date": "2025-01-01", "end_date": "2025-03-31"})

        rep_mod.report_service.get_cluster_report.assert_awaited_once_with(
            None, "2025-01-01", "2025-03-31"
        )


class TestOperatorReport:
    URL = "/api/reports/operators"

    def test_super_admin_gets_report(self, client, mock_report_services):
        import app.routes.reports as rep_mod

        rep_mod.report_service._resolve_report_scope = AsyncMock(return_value=None)
        rep_mod.report_service.get_operator_report = AsyncMock(
            return_value={"operators": [{"operator_id": 1}]}
        )

        resp = client.get(self.URL)

        assert resp.status_code == 200
        assert resp.json()["data"]["operators"][0]["operator_id"] == 1

    def test_passes_date_params(self, client, mock_report_services):
        import app.routes.reports as rep_mod

        rep_mod.report_service._resolve_report_scope = AsyncMock(return_value=None)
        rep_mod.report_service.get_operator_report = AsyncMock(
            return_value={"operators": []}
        )

        client.get(self.URL, params={"start_date": "2025-01-01", "end_date": "2025-03-31"})

        rep_mod.report_service.get_operator_report.assert_awaited_once_with(
            None, "2025-01-01", "2025-03-31"
        )


class TestUserActivityReport:
    URL = "/api/reports/user-activity"

    def test_super_admin_gets_report(self, client, mock_report_services):
        import app.routes.reports as rep_mod

        rep_mod.report_service.get_user_activity_report = AsyncMock(
            return_value={"total_activities": 100}
        )

        resp = client.get(self.URL)

        assert resp.status_code == 200
        assert resp.json()["data"]["total_activities"] == 100

    def test_operator_returns_403(self, client, set_role):
        set_role("operator")
        resp = client.get(self.URL)
        assert resp.status_code == 403


class TestDeviceUtilizationReport:
    URL = "/api/reports/device-utilization"

    def test_super_admin_gets_report(self, client, mock_report_services):
        import app.routes.reports as rep_mod

        rep_mod.report_service.get_device_utilization_report = AsyncMock(
            return_value={"utilization_rate": 75.5}
        )

        resp = client.get(self.URL)

        assert resp.status_code == 200
        assert resp.json()["data"]["utilization_rate"] == 75.5

    def test_operator_returns_403(self, client, set_role):
        set_role("operator")
        resp = client.get(self.URL)
        assert resp.status_code == 403


class TestDistributionExcelReport:
    URL = "/api/reports/distribution-excel"
    EXPORT_RESPONSE = {
        "content": b"fake-xlsx-content",
        "filename": "sub-distributor-device-report_all-time_20260101_000000.xlsx",
        "media_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }

    def test_super_admin_gets_workbook(self, client, mock_report_services):
        import app.routes.reports as rep_mod

        rep_mod.distribution_report_service.get_distribution_report_export = AsyncMock(
            return_value=self.EXPORT_RESPONSE
        )

        resp = client.get(self.URL)

        assert resp.status_code == 200
        assert resp.content == b"fake-xlsx-content"
        assert resp.headers["content-type"].startswith(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        assert "sub-distributor-device-report" in resp.headers["content-disposition"]

    def test_passes_date_params_and_actor_name(self, client, mock_report_services):
        import app.routes.reports as rep_mod

        rep_mod.distribution_report_service.get_distribution_report_export = AsyncMock(
            return_value=self.EXPORT_RESPONSE
        )

        client.get(self.URL, params={"start_date": "2026-01-01", "end_date": "2026-01-31"})

        rep_mod.distribution_report_service.get_distribution_report_export.assert_awaited_once_with(
            start_date="2026-01-01",
            end_date="2026-01-31",
            generated_by="Admin",
            sub_distributor_id=None,
        )
        rep_mod.log_business_activity.assert_awaited_once()

    def test_passes_sub_distributor_filter(self, client, mock_report_services):
        import app.routes.reports as rep_mod

        rep_mod.distribution_report_service.get_distribution_report_export = AsyncMock(
            return_value=self.EXPORT_RESPONSE
        )

        resp = client.get(self.URL, params={"sub_distributor_id": 7})

        assert resp.status_code == 200
        rep_mod.distribution_report_service.get_distribution_report_export.assert_awaited_once_with(
            start_date=None,
            end_date=None,
            generated_by="Admin",
            sub_distributor_id=7,
        )
        logged_description = rep_mod.log_business_activity.await_args.kwargs["description"]
        assert "for sub-distributor 7" in logged_description

    def test_unknown_sub_distributor_returns_404(self, client, mock_report_services):
        import app.routes.reports as rep_mod

        rep_mod.distribution_report_service.get_distribution_report_export = AsyncMock(
            side_effect=ValueError("Active sub-distributor not found")
        )

        resp = client.get(self.URL, params={"sub_distributor_id": 99})

        assert resp.status_code == 404
        assert "sub-distributor" in resp.json()["detail"].lower()

    def test_manager_gets_workbook(self, client, set_role, mock_report_services):
        set_role("manager")
        import app.routes.reports as rep_mod

        rep_mod.distribution_report_service.get_distribution_report_export = AsyncMock(
            return_value=self.EXPORT_RESPONSE
        )

        resp = client.get(self.URL)
        assert resp.status_code == 200

    def test_md_director_gets_workbook(self, client, set_role, mock_report_services):
        set_role("md_director")
        import app.routes.reports as rep_mod

        rep_mod.distribution_report_service.get_distribution_report_export = AsyncMock(
            return_value=self.EXPORT_RESPONSE
        )

        resp = client.get(self.URL)
        assert resp.status_code == 200

    def test_pdic_staff_gets_workbook(self, client, set_role, mock_report_services):
        set_role("pdic_staff")
        import app.routes.reports as rep_mod

        rep_mod.distribution_report_service.get_distribution_report_export = AsyncMock(
            return_value=self.EXPORT_RESPONSE
        )

        resp = client.get(self.URL)
        assert resp.status_code == 200

    def test_operator_returns_403(self, client, set_role):
        set_role("operator")
        resp = client.get(self.URL)
        assert resp.status_code == 403

    def test_sub_distributor_returns_403(self, client, set_role):
        set_role("sub_distributor")
        resp = client.get(self.URL)
        assert resp.status_code == 403

    def test_invalid_range_returns_400(self, client, mock_report_services):
        import app.routes.reports as rep_mod

        resp = client.get(
            self.URL, params={"start_date": "2026-02-01", "end_date": "2026-01-01"}
        )

        assert resp.status_code == 400
        assert "start_date" in resp.json()["detail"]
        rep_mod.distribution_report_service.get_distribution_report_export.assert_not_called()

    def test_service_error_returns_500(self, client, mock_report_services):
        import app.routes.reports as rep_mod

        rep_mod.distribution_report_service.get_distribution_report_export = AsyncMock(
            side_effect=RuntimeError("Export failed")
        )

        resp = client.get(self.URL)
        assert resp.status_code == 500
        assert "internal error" in resp.json()["detail"].lower()

