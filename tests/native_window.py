"""Run on a test GTK display, using only generated logs in a private temp folder."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'plugins/codex-token-meter/skills/codex-usage/scripts'))
import settings
from settings import GLib, Gtk, Adw, model


def fixture(home, num, inputs, model_name='gpt-6.2-astra', days=0, hour=8):
    ts = (datetime.now(timezone.utc) - timedelta(days=days)).replace(hour=hour, minute=0, second=0)
    amount = dict(input_tokens=inputs, cached_input_tokens=inputs*89//100, output_tokens=inputs//16,
                  reasoning_output_tokens=inputs//32, total_tokens=inputs+inputs//16)
    rows = [
        dict(type='session_meta', payload=dict(id=f'aaaa-{num:08d}', cwd=f'/test/project-{num%4}', source='cli')),
        dict(type='turn_context', timestamp=ts.isoformat(), payload=dict(model=model_name,effort='high')),
        dict(type='event_msg', timestamp=ts.isoformat(), payload=dict(type='token_count',
             info=dict(last_token_usage=amount,total_token_usage=amount))),
    ]
    (home/'sessions'/f'{num}.jsonl').write_text(''.join(json.dumps(row)+'\n' for row in rows))
    return amount['total_tokens']


def run(tmp):
    home = tmp/'home'
    folder = tmp/'reports'
    (home/'sessions').mkdir(parents=True)
    numbers = [2,0,0,0,0,0,8,13,24,18,43,66,27,15,35,61,78,46,24,40,0,0,0,0]
    total = sum(fixture(home, i, n*2417, 'gpt-6.2-sol' if i%3==0 else 'gpt-6.2-astra', hour=i)
                for i,n in enumerate(numbers) if n)
    for k in range(1, 80):
        fixture(home, k+100, (k*746341)%1980000, days=k)
    model.save_preferences(folder/'settings.json',dict(model.DEFAULTS,appearance=2))
    app = settings.Meter(home, folder, 'UTC', 'local.Codex.MeterTests')
    passed = False

    def snap(name):
        w = app.window
        if not os.environ.get('METER_SHOTS'):
            return
        width, height = w.get_default_size()
        w.allocate(max(width, w.measure(Gtk.Orientation.HORIZONTAL,-1).minimum),height,-1,None)
        paintable = Gtk.WidgetPaintable.new(w)
        shot = Gtk.Snapshot()
        paintable.snapshot(shot,w.get_width(),w.get_height())
        node = shot.to_node()
        if not node:
            shot = Gtk.Snapshot()
            shot.render_background(w.get_style_context(),0,0,w.get_width(),w.get_height())
            w.snapshot_child(w.get_first_child(), shot)
            node = shot.to_node()
        texture = w.get_renderer().render_texture(node,None)
        assert texture.save_to_png(str(Path(os.environ['METER_SHOTS'])/(name+'.png')))

    def steps():
        nonlocal passed
        assert app.window and app.snapshot and app.timer
        Gtk.Settings.get_default().set_property("gtk-enable-animations", False)
        assert app.total.get_text() == f'{total:,}'
        assert app.rate.get_text()=='89.0%'
        assert not list(folder.glob('*.html'))
        yield
        snap('overview')
        app.chart.select(7)
        assert '07:00' in app.axis[1].get_text()
        app.chart.select(None)
        for key in model.PERIODS:
            app.periods.set_active_name(key)
            assert sum(n for _,n in app.chart.bars) == app.amount['total']
        app.nav.push_by_tag('quality')
        yield
        b=settings.benchmark
        assert not app.score_button.get_sensitive()
        app.make_paper()
        assert app.score_button.get_sensitive()
        key=app.profile['key']
        assert key.endswith('@high')
        pending=b.read(folder/b.FILE)[key]['pending']
        prompt,answers=b.generate(pending['seed'],pending['id'])
        assert prompt==app.profile['pending']['prompt']
        app.answer.set_text('|'.join((pending['id'],*answers)))
        app.draw_quality()
        assert app.answer.get_text()
        app.score_button.emit('clicked')
        assert '100 / 100' in app.score_row.get_title() and app.answer.get_text()==''
        assert '1/5' in app.verdict_row.get_title()
        assert not app.score_button.get_sensitive()
        app.mode.set_selected(1)
        app.make_paper()
        assert app.profile['pending']['mode']=='context'
        pending=b.read(folder/b.FILE)[key]['pending']
        app.answer.set_text(pending['id']+'|?'*20)
        app.score_button.emit('clicked')
        assert '不计入预警' in app.score_row.get_title() and app.answer.get_text()==''
        assert app.history_row.get_visible()
        snap('quality')
        app.nav.pop()
        app.nav.push_by_tag('preferences')
        yield
        snap('preferences')
        app.auto.set_active(False)
        assert app.timer is None
        app.default_range.set_selected(1)
        app.appearance.set_selected(1)
        assert model.preferences(folder/'settings.json')==dict(auto=False,appearance=1,period='7d')
        app.nav.pop()
        app.periods.set_active_name('7d')
        yield
        snap('light')
        assert app.amount['total']>total
        assert sum(n for _,n in app.chart.bars)==app.amount['total']
        app.nav.push_by_tag('details')
        yield
        snap('details')
        for i, key in enumerate(model.GROUPS):
            app.grouping.set_selected(i)
            assert app.dimension == key
        app.more()
        app.nav.pop()
        app.nav.push_by_tag('prices')
        yield
        snap('prices')
        app.nav.pop()
        app.periods.set_active_name('all')
        more = fixture(home, 99, 998, 'unpriced <demo>')
        before = app.amount['total']
        app.refresh(True)
        yield
        assert app.period == 'all' and app.amount['total']==before+more
        assert str(more) in app.cost.get_subtitle().replace(',','')
        app.auto.set_active(True)
        app.tick()
        yield
        assert not app.busy
        app.periods.set_active_name('today')
        app.window.set_default_size(400,640)
        yield
        snap('compact')
        app.nav.push_by_tag('details')
        app.grouping.set_selected(0)
        yield
        snap('models')
        assert app.window.get_width()<=500
        app.window.close()
        assert app.timer is None
        passed = True
        print('OK GTK overview, styles, five periods, grouped details, navigation, rates, refresh and close')

    it = steps()
    def step():
        if app.busy or not app.window or not app.window.get_mapped() or app.window.get_width() < 10:
            return True
        try:
            next(it)
            return True
        except StopIteration:
            return False
        except Exception:
            traceback.print_exc()
            app.quit()
            return False
    GLib.timeout_add(770,step)
    GLib.timeout_add_seconds(16,app.quit)
    app.run(['meter-test'])
    if not passed:
        raise SystemExit('native checks failed')


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as temp:
        run(Path(temp))
