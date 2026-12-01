import os

from playwright.sync_api import Page, expect


def test_optional_pipeline_failure_demonstration():
    if os.getenv("DEMO_FAIL_PLAYWRIGHT") == "1":
        raise AssertionError("Fallo intencional de demostración: Playwright bloquea el deploy.")


def test_weather_dashboard_loads_api_data(page: Page):
    page.goto(os.getenv("BASE_URL", "http://127.0.0.1:8000"))

    expect(page.get_by_role("heading", name="Clima de hoy")).to_be_visible()
    expect(page.locator("#city")).to_have_text("Querétaro")
    expect(page.locator("#temperature")).to_have_text("25°")
    expect(page.locator("#humidity")).to_have_text("45%")


def test_selecting_city_updates_dashboard(page: Page):
    page.goto(os.getenv("BASE_URL", "http://127.0.0.1:8000"))
    page.get_by_role("button", name="Monterrey").click()

    expect(page.locator("#city")).to_have_text("Monterrey")
    expect(page.locator("#temperature")).to_have_text("31°")
    expect(page.get_by_role("button", name="Monterrey")).to_have_attribute(
        "aria-pressed", "true"
    )
