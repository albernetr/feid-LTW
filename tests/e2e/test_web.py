"""The web application with a simulated browser: who may enter, that every page opens and the pieces of the design system."""
import asyncio

import pytest
from nicegui import app
from nicegui.testing import User

PASSWORD = 'una-clave-larga'
ROUTES = ('/', '/resumen', '/workbench', '/projects', '/module-groups', '/modules', '/environments', '/environments/edit', '/stories',
          '/stories/edit', '/test-specs', '/test-specs/edit', '/report-designer', '/cases', '/ui-cases', '/chat', '/features', '/suites',
          '/suite-groups', '/observer', '/schedules', '/sequences', '/datasets', '/integrations', '/runs', '/defects', '/portable',
          '/reports/user-story', '/models', '/storage', '/users')


async def eventually(condition, seconds=8):
    for _ in range(int(seconds * 10)):
        await asyncio.sleep(0.1)
        try:
            if condition():
                return
        except Exception:
            pass
    assert condition()


@pytest.fixture
def account(call):
    return call('governance.accounts.register', first_name='Ana', last_name='Pérez', email='ana@acme.com', sign_in='PASSWORD',
                password=PASSWORD)['account']


@pytest.fixture
async def signed_in(account, user: User) -> User:
    await user.open('/login')
    with user:
        app.storage.user['user_id'] = account['id']
    return user


# --------------------------------------------------------------------------- entering

async def test_the_first_account_is_made_and_enters(user: User, call):
    await user.open('/login')
    for field, value in (('first', 'Ana'), ('last', 'Pérez'), ('email', 'ana@acme.com'), ('password', PASSWORD), ('confirm', PASSWORD)):
        user.find(marker=f'login-boot-{field}').type(value)
    user.find(marker='login-boot-submit').click()
    await eventually(lambda: user.client.page.path == '/')
    assert [a['email'] for a in call('governance.accounts.list')['accounts']] == ['ana@acme.com']


async def test_a_page_asks_to_sign_in(user: User, account):
    await user.open('/projects')
    await user.should_see(marker='login-email')


async def test_a_wrong_password_does_not_enter_and_the_right_one_does(user: User, account):
    await user.open('/login')
    user.find(marker='login-email').type('ana@acme.com')
    user.find(marker='login-password').type('otra')
    user.find(marker='login-submit').click()
    await user.should_see('incorrectos', retries=20)
    user.find(marker='login-password').clear().type(PASSWORD)
    user.find(marker='login-submit').click()
    await eventually(lambda: user.client.page.path == '/')


async def test_a_deleted_account_is_out(signed_in: User, account, call):
    call('governance.accounts.register', first_name='Otra', last_name='Cuenta', email='otra@acme.com', sign_in='PASSWORD',
         password=PASSWORD)
    call('governance.accounts.delete', account_id=account['id'])
    await signed_in.open('/projects')
    await signed_in.should_see(marker='login-email')


# --------------------------------------------------------------------------- pages

@pytest.mark.parametrize('route', ROUTES)
async def test_every_page_opens(signed_in: User, account, project, installation, route):
    installation.as_(installation.person(account['id']))('projects.active.set', {'project_id': project.id})
    await signed_in.open(route)
    await signed_in.should_not_see('500')
    await signed_in.should_not_see(marker='login-email')


async def test_a_story_is_written_and_found(signed_in: User, account, project, installation):
    installation.as_(installation.person(account['id']))('projects.active.set', {'project_id': project.id})
    await signed_in.open('/stories/edit')
    await signed_in.should_see('Asistente de IA')
    signed_in.find(marker='requirement-title').type('Recuperar el acceso')
    signed_in.find(marker='requirement-save').click()
    await eventually(lambda: project('requirements.list')['requirements'])
    found = project('requirements.list')['requirements'][0]
    assert found['title'] == 'Recuperar el acceso' and found['created_by'] == account['id']
    await signed_in.open('/stories')
    await signed_in.should_see('Requisitos')


# --------------------------------------------------------------------------- the design system

async def test_the_layout_shows_its_rail_its_centre_and_at_most_three_panels(user: User):
    await user.open('/layouts/demo')
    await user.should_see(marker='layouts_demo-rail-general')
    await user.should_not_see(marker='layouts_demo-rail-document')      # an anchor of the centre has no tab
    user.find(marker='layouts_demo-rail-detalles').click()
    await user.should_see('Otro grupo')
    await user.open('/layouts/demo-cap-test')
    for key in ('a', 'b', 'c'):
        user.find(marker=f'btn-add-{key}').click()
    await user.should_see('3 paneles abiertos en el centro')
    await user.should_not_see(marker='cap_test-center-c')


async def test_the_rail_collapses_and_comes_back(user: User):
    await user.open('/layouts/demo')

    def split():
        return user.find(marker='layouts_demo-main-split').elements.pop()._props['model-value']
    before = split()
    user.find(marker='layouts_demo-rail-general').click()
    assert split() == 95
    user.find(marker='layouts_demo-rail-general').click()
    assert split() == before


async def test_the_assistant_answers_remembers_and_forgets(user: User):
    await user.open('/assistant/demo')
    await user.should_see('Escribe algo para empezar.')
    user.find(marker='demo-assistant-input').type('eco hola')
    user.find(marker='demo-assistant-send').click()
    await user.should_see('Dijiste: eco hola')
    user.find(marker='demo-assistant-input').type('otra cosa')
    user.find(marker='demo-assistant-send').click()
    await user.should_see('No reconocí ninguna intención')
    await user.open('/assistant/demo')
    await user.should_see('Dijiste: eco hola')
    user.find(marker='demo-assistant-menu').click()
    user.find(marker='assistant-memory-clear').click()
    await user.should_see('¿Borrar todo lo hablado')
    user.find(marker='confirm-dialog-accept').click()
    await user.should_not_see('Dijiste: eco hola')
