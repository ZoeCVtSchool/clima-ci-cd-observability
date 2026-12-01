import os
import time

from playwright.sync_api import Page, expect


def test_registration_login_and_logout_from_browser(page: Page):
    base_url = os.getenv("BASE_URL", "http://127.0.0.1:8000")
    email = f"browser-{time.time_ns()}@example.com"
    password = "Browser-Test-Password-1!"

    page.goto(base_url)
    page.get_by_role("button", name="Cuenta").click()
    page.locator("#register-name").fill("Nora Navegadora")
    page.locator("#register-email").fill(email)
    page.get_by_label("Contraseña (mínimo 12 caracteres)").fill(password)
    page.get_by_role("button", name="Registrarme").click()
    expect(page.locator("#register-message")).to_contain_text("Registro exitoso")

    page.get_by_label("Contraseña", exact=True).fill(password)
    page.get_by_role("button", name="Entrar").click()
    expect(page.locator("#session-status")).to_contain_text("Nora Navegadora")
    expect(page.locator("#signed-in-card")).to_be_visible()

    page.get_by_role("button", name="Cerrar sesión").click()
    expect(page.locator("#session-status")).to_contain_text("Sesión no iniciada")
    expect(page.locator("#signed-in-card")).to_be_hidden()


def test_authenticated_user_can_create_view_edit_and_delete_users(page: Page):
    base_url = os.getenv("BASE_URL", "http://127.0.0.1:8000")
    suffix = time.time_ns()
    owner_email = f"owner-{suffix}@example.com"
    target_email = f"target-{suffix}@example.com"
    password = "Browser-Test-Password-1!"

    page.goto(base_url)
    page.get_by_role("button", name="Cuenta").click()
    page.locator("#register-name").fill("Dueña de prueba")
    page.locator("#register-email").fill(owner_email)
    page.get_by_label("Contraseña (mínimo 12 caracteres)").fill(password)
    page.get_by_role("button", name="Registrarme").click()
    expect(page.locator("#register-message")).to_contain_text("Registro exitoso")
    page.get_by_label("Contraseña", exact=True).fill(password)
    page.get_by_role("button", name="Entrar").click()
    expect(page.locator("#session-status")).to_contain_text("Dueña de prueba")

    page.get_by_role("button", name="Usuarios").click()
    expect(page.locator("#users-workspace")).to_be_visible()
    page.locator("#user-name").fill("Usuario para CRUD")
    page.locator("#user-email").fill(target_email)
    page.get_by_label("Contraseña (mínimo 12 caracteres; opcional al editar)").fill(password)
    page.get_by_role("button", name="Guardar").click()
    expect(page.locator("#user-list")).to_contain_text(target_email)

    target_row = page.locator(".user-row").filter(has_text=target_email)
    target_row.get_by_role("button", name="Ver").click()
    expect(page.locator("#user-detail-content")).to_contain_text("Usuario para CRUD")

    target_row.get_by_role("button", name="Editar").click()
    page.locator("#user-name").fill("Usuario actualizado")
    page.get_by_role("button", name="Guardar").click()
    expect(page.locator("#user-list")).to_contain_text("Usuario actualizado")

    page.on("dialog", lambda dialog: dialog.accept())
    page.locator(".user-row").filter(has_text=target_email).get_by_role(
        "button", name="Eliminar"
    ).click()
    expect(page.locator("#user-list")).not_to_contain_text(target_email)
