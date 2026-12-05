"""The web application with a simulated browser: who may enter, that every page opens and the pieces of the design system."""
import asyncio
import json

import pytest
from nicegui import app, ui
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
    await signed_in.should_not_see('Server error')   # NiceGUI's error page; a «500» may be a value on the page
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


async def test_a_story_is_seen_as_it_is_written_with_the_assistant_where_one_wants(signed_in: User, account, project, installation):
    installation.as_(installation.person(account['id']))('projects.active.set', {'project_id': project.id})
    story = project('requirements.create', title='Cobrar', schema_ref='user_story', attributes={'as_a': 'cajera'})
    await signed_in.open(f'/stories/edit?id={story["id"]}')
    await signed_in.should_see(marker='requirement-center-document')
    await signed_in.should_see(marker='requirement-assistant-bottom')
    written = lambda: 'cajera de turno' in ''.join(e.content for e in signed_in.find(kind=ui.html).elements)      # noqa: E731
    signed_in.find(marker='schema-field-as_a').type(' de turno')
    await eventually(written)                                          # the document, after the pause
    signed_in.find(marker='requirement-assistant-place').click()
    signed_in.find(marker='requirement-assistant-place-center').click()
    await signed_in.should_see(marker='requirement-center-assistant')
    await signed_in.should_not_see(marker='requirement-assistant-bottom')
    signed_in.find(marker='requirement-center-close-assistant').click()
    await signed_in.should_see(marker='requirement-assistant-bottom')


async def test_a_panel_taken_to_the_centre_is_not_drawn_twice(signed_in: User, account, project, installation):
    installation.as_(installation.person(account['id']))('projects.active.set', {'project_id': project.id})
    story = project('requirements.create', title='Cobrar', criteria=[{'text': 'uno'}])
    await signed_in.open(f'/test-specs/edit?story_id={story["id"]}')
    signed_in.find(marker='spec-rail-criteria').click()
    signed_in.find(marker='spec-to-center-criteria').click()
    await signed_in.should_see(marker='spec-center-criteria')
    criterion = story['criteria'][0]['id']
    assert len(signed_in.find(marker=f'spec-criterion-check-{criterion}').elements) == 1
    signed_in.find(marker=f'spec-criterion-detail-{criterion}').click()
    await signed_in.should_see('Pendiente: todavía no lo verifica')
    signed_in.find(marker='spec-bring-back-criteria').click()
    await signed_in.should_not_see(marker='spec-center-criteria')
    await signed_in.should_see(marker='spec-to-center-criteria')


async def test_what_the_assistant_proposes_goes_to_the_form_and_is_not_saved(signed_in: User, account, project, installation, model):
    installation.as_(installation.person(account['id']))('projects.active.set', {'project_id': project.id})
    spec = project('test_design.specifications.create', title='Cobro')
    model.server.replies = [json.dumps({'title': 'Cobro refinado', 'preconditions': 'caja abierta', 'priority': 'high', 'type': 'smoke',
                                        'steps': [{'action': 'pagar', 'expected': 'recibo'}]})]
    await signed_in.open(f'/test-specs/edit?id={spec["id"]}')
    signed_in.find(marker='spec-assistant-input').type('refina el caso')
    signed_in.find(marker='spec-assistant-send').click()
    await signed_in.should_see('Refiné el caso de prueba', retries=20)
    await eventually(lambda: {e.value for e in signed_in.find(marker='spec-title').elements} == {'Cobro refinado'})
    assert project('test_design.specifications.get', specification_id=spec['id'])['title'] == 'Cobro'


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


async def test_the_workbench_remembers_a_favourite_tab_and_moves_between_views(signed_in: User, account, project, installation):
    installation.as_(installation.person(account['id']))('projects.active.set', {'project_id': project.id})
    await signed_in.open('/workbench')
    await signed_in.should_see(marker='wb-view')
    signed_in.find(marker='wb-tab-pin').trigger('click.stop')   # .stop: the star does not also select the tab

    def remembered():
        with signed_in:
            return app.storage.user.get(f'workbench_tabs:{account["id"]}') or {}
    await eventually(lambda: any(t.get('pinned') for t in remembered().get('tabs', [])))
    signed_in.find(marker='wb-view').click()
    signed_in.find('Pruebas UI').click()
    signed_in.find(marker='wb-view').trigger('popupHide')      # the view changes when its list closes (WB-21)
    await signed_in.should_see('Solo pruebas UI')
    await signed_in.should_see(marker='wb-run')       # a new focused view opens with a tab of its kind
