#!/usr/bin/env python3
"""刻度 — standalone GNOME settings window. No browser or background service."""
import argparse
import os
from pathlib import Path
import threading

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gdk, Gio, GLib, Graphene, Gsk, Gtk

import settings_data as model
import usage
import benchmark

APP_ID = 'local.Codex.TokenMeter'
SCHEMES = (Adw.ColorScheme.DEFAULT, Adw.ColorScheme.FORCE_LIGHT, Adw.ColorScheme.FORCE_DARK)
CSS = b"""
.meter-hero {font-size: 2.18em; font-weight: 700; letter-spacing: -1px;}
.meter-value {font-weight: 600;}
.meter-value, .meter-hero, .meter-axis {font-feature-settings: "tnum";}
.meter-axis {font-size: .83em; opacity: .72;}
"""


def stack(spacing=0):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)


def label(text='', *classes):
    return Gtk.Label(label=text, xalign=0, css_classes=list(classes))


def margins(widget, x, y):
    widget.set_margin_start(x)
    widget.set_margin_end(x)
    widget.set_margin_top(y)
    widget.set_margin_bottom(y)
    return widget


def button(icon, title, action):
    b = Gtk.Button(icon_name=icon, tooltip_text=title)
    b.update_property([Gtk.AccessibleProperty.LABEL], [title])
    b.connect('clicked', lambda _: action())
    return b


def row(group, title, subtitle='', action=None):
    item = Adw.ActionRow(use_markup=False)
    item.set_title(title)
    item.set_subtitle(subtitle)
    value = label('', 'meter-value')
    value.set_selectable(True)
    item.add_suffix(value)
    if action:
        item.set_activatable(True)
        item.add_suffix(Gtk.Image(icon_name='go-next-symbolic', css_classes=['dim-label']))
        item.connect('activated', lambda _: action())
    group.add(item)
    return item, value


def choice(group, title, labels, selected, changed):
    item = Adw.ComboRow(title=title, model=Gtk.StringList.new(labels), selected=selected)
    item.connect('notify::selected', lambda r, _: changed(r.get_selected()))
    group.add(item)
    return item


class Chart(Gtk.Widget):
    """Draw with GTK's renderer, without a web view or a Cairo Python dependency."""
    def __init__(self, hint):
        super().__init__(height_request=68, hexpand=True, focusable=True)
        self.hint = hint
        self.bars = []
        self.index = None
        self.update_property([Gtk.AccessibleProperty.LABEL], ['Token 趋势，使用左右方向键查看各时段用量'])
        motion = Gtk.EventControllerMotion()
        motion.connect('motion', lambda _, x, y: self.select(int(x*len(self.bars)/max(1,self.get_width()))))
        motion.connect('leave', lambda _: self.select(None))
        self.add_controller(motion)
        focus = Gtk.EventControllerFocus()
        focus.connect('leave', lambda _: self.select(None))
        self.add_controller(focus)
        keys = Gtk.EventControllerKey()
        keys.connect('key-pressed', self.key)
        self.add_controller(keys)
        Adw.StyleManager.get_default().connect('notify::accent-color', self.recolor)
        Adw.StyleManager.get_default().connect('notify::dark', self.recolor)

    def recolor(self, *_):
        self.queue_draw()

    def key(self, _, key, *_args):
        if key not in (Gdk.KEY_Left, Gdk.KEY_Right) or not self.bars:
            return False
        delta = 1 if key == Gdk.KEY_Right else -1
        self.select((self.index if self.index is not None else self.peak) + delta)
        return True

    def set_bars(self, bars):
        self.bars = bars
        self.peak = max(range(len(bars)), key=lambda i: bars[i][1])
        self.select(None)

    def select(self, index):
        if not self.bars:
            return
        self.index = None if index is None else min(len(self.bars)-1, max(index, 0))
        when, n = self.bars[self.peak if self.index is None else self.index]
        prefix = '峰值 ' if self.index is None else ''
        self.hint.set_text(f'{prefix}{when}  ·  {n:,}' if n or self.index is not None else '暂无用量')
        self.queue_draw()

    def do_snapshot(self, snapshot):
        if not self.bars:
            return
        w, h = self.get_width(), self.get_height()
        step = w / len(self.bars)
        width = max(1, min(step*.66, 36))
        peak = max(1, self.bars[self.peak][1])
        color = Adw.StyleManager.get_default().get_accent_color_rgba()
        gray = self.get_color()
        gray.alpha = .08
        for y in (0, h//2, h-1):
            snapshot.append_color(gray, Graphene.Rect().init(0, y, w, 1))
        gray.alpha = .2
        for i, (_, n) in enumerate(self.bars):
            height = max(3 if n else 2, round(h*n/peak))
            left = round(step*(i+.5) - width/2)
            bounds = Graphene.Rect().init(left, h-height, round(width), height)
            clip = Gsk.RoundedRect()
            clip.init_from_rect(bounds, min(3, height/2))
            color.alpha = 1 if i == self.index else (.8 if self.index is None else .45)
            snapshot.push_rounded_clip(clip)
            snapshot.append_color(color if n else gray, bounds)
            snapshot.pop()


class Meter(Adw.Application):
    def __init__(self, home, folder, tz, app_id=APP_ID):
        super().__init__(application_id=app_id)
        self.home, self.folder, self.tz = home, folder, tz
        self.pref_path = folder/'settings.json'
        self.prefs = model.preferences(self.pref_path)
        self.period = self.prefs['period']
        self.dimension = 'model'
        self.snapshot = None
        self.busy = False
        self.window = None
        self.timer = None
        self.limit = 12

    def do_activate(self):
        if self.window:
            self.window.present()
            self.refresh()
            return
        self.get_style_manager().set_color_scheme(SCHEMES[self.prefs['appearance']])
        css = Gtk.CssProvider()
        css.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.window = Adw.ApplicationWindow(application=self, title='刻度 · Codex 用量',
                                            default_width=600, default_height=762)
        self.overlay = Adw.ToastOverlay()
        self.nav = Adw.NavigationView()
        self.overlay.set_child(self.nav)
        self.window.set_content(self.overlay)
        self.overview()
        self.build_quality()
        self.build_preferences()
        self.details()
        self.build_prices()
        self.nav.connect('notify::visible-page', lambda *_: self.draw_details())
        self.window.connect('close-request', self.closing)
        controller = Gtk.EventControllerKey()
        controller.connect('key-pressed', self.shortcut)
        self.window.add_controller(controller)
        self.window.present()
        self.schedule()
        self.refresh()

    def page(self, tag, title):
        page = Adw.ToolbarView()
        header = Adw.HeaderBar()
        page.add_top_bar(header)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        container = margins(stack(16), 18, 12)
        scroll.set_child(Adw.Clamp(child=container, maximum_size=640, tightening_threshold=460))
        page.set_content(scroll)
        self.nav.add(Adw.NavigationPage(child=page, title=title, tag=tag))
        return header, container

    def overview(self):
        header, body = self.page('overview', '刻度 · Codex 用量')
        self.title_widget = Adw.WindowTitle(title='刻度 · Codex 用量', subtitle='正在读取本机记录…')
        header.set_title_widget(self.title_widget)
        self.refresh_btn = button('view-refresh-symbolic', '立即刷新 (Ctrl+R)', lambda: self.refresh(True))
        header.pack_start(self.refresh_btn)
        header.pack_end(button('preferences-system-symbolic', '设置', lambda: self.nav.push_by_tag('preferences')))
        self.periods = Adw.ToggleGroup(homogeneous=True, hexpand=True)
        for key, text in model.PERIODS.items():
            self.periods.add(Adw.Toggle(name=key, label=text))
        self.periods.set_active_name(self.period)
        self.periods.connect('notify::active-name', self.select_period)
        body.append(self.periods)
        self.notice = label('', 'warning', 'caption')
        self.notice.set_wrap(True)
        self.notice.set_visible(False)
        body.append(self.notice)
        summary = Adw.PreferencesGroup()
        body.append(summary)
        head = margins(stack(3), 16, 14)
        line = Gtk.Box(spacing=8)
        line.append(label('已用 Token', 'heading'))
        self.sessions = label('', 'dim-label', 'caption')
        self.sessions.set_hexpand(True)
        self.sessions.set_xalign(1)
        line.append(self.sessions)
        head.append(line)
        self.total = label('—', 'meter-hero')
        self.total.set_selectable(True)
        head.append(self.total)
        self.axis = [label('', 'meter-axis') for _ in range(3)]
        self.chart = Chart(self.axis[1])
        self.chart.set_margin_top(9)
        self.chart.set_margin_bottom(2)
        head.append(self.chart)
        axis = Gtk.Box(spacing=6)
        self.axis[1].set_hexpand(True)
        self.axis[1].set_xalign(.5)
        for item in self.axis:
            axis.append(item)
        head.append(axis)
        summary.add(Adw.PreferencesRow(child=head, activatable=False, selectable=False))
        self.cost, self.price = row(summary, 'API 等价估算', '美元标准价 · 非实际账单',
                                    lambda: self.nav.push_by_tag('prices'))
        details = Adw.PreferencesGroup(title='用量构成')
        body.append(details)
        self.input_row, self.inputs = row(details, '输入')
        self.output_row, self.outputs = row(details, '输出')
        hit, self.rate = row(details, '输入缓存命中率')
        self.progress = Gtk.ProgressBar(width_request=94, valign=Gtk.Align.CENTER)
        hit.add_suffix(self.progress)
        _, self.net = row(details, '扣除缓存后的用量')
        links = Adw.PreferencesGroup()
        body.append(links)
        self.quality_row, _ = row(links, '模型表现', '主会话设置变化与六维测验',
                                  lambda: self.nav.push_by_tag('quality'))
        self.quality_row.add_prefix(Gtk.Image(icon_name='view-reveal-symbolic'))
        self.details_row, _ = row(links, '用量明细', '按模型、项目、来源、日期、会话或线程查看',
                                  lambda: self.nav.push_by_tag('details'))
        self.details_row.add_prefix(Gtk.Image(icon_name='view-list-symbolic'))
        self.cost.set_sensitive(False)
        self.details_row.set_sensitive(False)

    def build_quality(self):
        header, body=self.page('quality','模型表现')
        header.pack_end(button('view-refresh-symbolic','立即刷新',lambda:self.refresh(True)))
        self.bench_groups=[]
        self.profile=None
        grades=Adw.PreferencesGroup(title='六维测验',
            description='请选择实际答题的模型和推理档位。同一设置的前 5 次新会话测验建立基准，已有会话只作对照。')
        body.append(grades)
        self.picker=choice(grades,'模型与档位',[],0,self.pick_profile)
        self.verdict_row,_=row(grades,'正在读取记录…')
        self.score_row,_=row(grades,'暂无成绩')
        self.daily_row,_=row(grades,'今天')
        actions=Adw.PreferencesGroup(title='动态试卷 · 20 题',
            description='复制题目后，手动发给待测模型，再粘贴整行回复。发题会消耗用量。换卷将使本组未评分的旧卷失效。')
        self.actions=actions
        body.append(actions)
        self.mode=choice(actions,'场景',['新会话 · 标准测验','已有会话 · 仅作对照'],0,lambda _:None)
        self.make_row,_=row(actions,'生成试卷',action=self.make_paper)
        self.copy_row,_=row(actions,'复制题目',action=self.copy_paper)
        self.answer=Adw.EntryRow(title='粘贴含卷号的整行回复')
        self.answer.set_max_length(1024)
        actions.add(self.answer)
        self.score_button=Gtk.Button(label='本地评分',css_classes=['suggested-action','pill'],halign=Gtk.Align.CENTER)
        self.score_button.connect('clicked',self.grade)
        body.append(self.score_button)
        self.actions.set_sensitive(False)
        self.score_button.set_sensitive(False)
        dims=Adw.PreferencesGroup(title='分项成绩',description='每题 5 分，右侧显示答对题数和总题数。')
        body.append(dims)
        self.dim_rows=[row(dims,name) for name,_,_ in benchmark.RUBRIC]
        results=Adw.PreferencesGroup(title='历史与说明',
            description='新会话得分低于基准至少 10 分且达到 2 个样本标准差，连续两次才预警。置信区间仅描述基准均值的不确定性。题型和会话环境都会影响得分，不能证明服务端换模。')
        body.append(results)
        self.history_row,_=row(results,'最近 10 次')
        self.legacy_row,_=row(results,'旧版八题 · 仅作存档')
        self.signals_group=Adw.PreferencesGroup(title='最近主会话',
            description='每 15 分钟随用量更新。模型、推理档位和上下文压缩变化单独列出，不参与测验评分。')
        self.signal_rows=[]
        body.append(self.signals_group)

    def pick_profile(self,index):
        if index>=len(self.bench_groups):
            return
        new=self.bench_groups[index]
        def pending_id(g):
            return ((g or {}).get('pending') or {}).get('id')
        if (not self.profile or new['key']!=self.profile['key'] or
                pending_id(new)!=pending_id(self.profile)):
            self.answer.set_text('')
            if new['pending']:
                self.mode.set_selected(int(new['pending']['mode']=='context'))
        self.profile=new
        p=new['pending']
        self.actions.set_sensitive(True)
        self.make_row.set_title('换一套' if p else '生成试卷')
        self.copy_row.set_sensitive(bool(p))
        self.copy_row.set_subtitle(p['id']+' · '+benchmark.MODES[p['mode']] if p else '请先生成试卷')
        self.answer.set_sensitive(bool(p))
        self.score_button.set_sensitive(bool(p))
        self.verdict_row.set_title(new['status'])
        self.verdict_row.set_subtitle(new['reference'])
        self.score_row.set_title(new['caption'])
        self.score_row.set_subtitle(new['errors'])
        self.daily_row.set_title(new['today'])
        self.daily_row.set_subtitle(new['threshold'])
        for (item,value),dim in zip(self.dim_rows,new['dimensions']):
            value.set_text(f"{dim['hits']} / {dim['n']}" if dim['hits'] is not None else f"{dim['n']} 题")
            sub=f"权重 {dim['weight']}%"
            if dim['baseline'] is not None:
                sub+=f" · 基准正确率 {dim['baseline']:g}%"
            item.set_subtitle(sub)
        self.history_row.set_subtitle('\n'.join(
            f"{r['at']}  ·  {r['kind']}  ·  {r['score']:g} 分" for r in reversed(new['history'])))
        self.history_row.set_visible(bool(new['history']))

    def show_scores(self,result):
        self.bench_groups=groups=result['groups']
        self.legacy_row.set_visible(bool(result['legacy']))
        self.legacy_row.set_subtitle('\n'.join(result['legacy']))
        if not groups:
            self.verdict_row.set_title(result.get('problem','暂无设置'))
            self.actions.set_sensitive(False)
            self.score_button.set_sensitive(False)
            return
        prior=(self.profile or {}).get('key')
        default=next((i for i,g in enumerate(groups) if g['pending']),0)
        chosen=next((i for i,g in enumerate(groups) if g['key']==prior),default)
        self.picker.freeze_notify()
        self.picker.set_model(Gtk.StringList.new([g['label'] for g in groups]))
        self.picker.set_selected(chosen)
        self.picker.thaw_notify()
        self.pick_profile(chosen)
        alert=next((g for g in groups if g['alert']),None)
        self.quality_row.set_subtitle(alert['label']+' · '+alert['status'] if alert else '主会话设置变化与六维测验')

    def submit_test(self,kind,**fields):
        if not self.profile:
            return
        try:
            result=benchmark.submit(self.folder,self.snapshot.get('signals',[]),self.tz,
                                    dict(kind=kind,profile=self.profile['key'],**fields))
        except ValueError as exc:
            self.toast(str(exc))
            return
        except OSError:
            self.toast('测验记录暂时不可用，请重试')
            return
        self.show_scores(result)
        self.toast('试卷已生成，请复制题目' if kind=='paper' else '已在本机评分并保存')

    def make_paper(self):
        if self.profile:
            prior=self.profile.get('pending') or {}
            self.submit_test('paper',mode='context' if self.mode.get_selected() else 'fresh',previous=prior.get('id'))

    def copy_paper(self):
        if self.profile and self.profile.get('pending'):
            self.window.get_clipboard().set(self.profile['pending']['prompt'])
            self.toast('题目已复制，请手动发送')

    def grade(self,*_):
        self.submit_test('grade',reply=self.answer.get_text())

    def draw_quality(self):
        for item in self.signal_rows:
            self.signals_group.remove(item)
        self.signal_rows.clear()
        records=self.snapshot.get('signals',[])
        for entry in records:
            item,_=row(self.signals_group,entry['title'],'\n'.join([entry['summary'],*entry['changes']]))
            self.signal_rows.append(item)
        if not records:
            self.signal_rows.append(row(self.signals_group,'暂无主会话设置记录')[0])
        self.show_scores(benchmark.dashboard(self.folder,records,self.tz))

    def build_preferences(self):
        _, body = self.page('preferences', '设置')
        group = Adw.PreferencesGroup(title='显示')
        body.append(group)
        self.appearance = choice(group, '外观', ['跟随系统', '浅色', '深色'], self.prefs['appearance'],
                                 lambda i: self.preference('appearance', i))
        self.default_range = choice(group, '启动时显示', list(model.PERIODS.values()),
                                    list(model.PERIODS).index(self.period),
                                    lambda i: self.preference('period', list(model.PERIODS)[i]))
        group = Adw.PreferencesGroup(title='更新')
        body.append(group)
        self.auto = Adw.SwitchRow(title='自动刷新', active=self.prefs['auto'],
                                  subtitle='窗口可见时，每 15 分钟读取一次本机用量')
        self.auto.connect('notify::active', lambda w, _: self.preference('auto', w.get_active()))
        group.add(self.auto)
        self.sync_row, _ = row(group, '立即刷新', action=lambda: self.refresh(True))
        self.sync_row.add_prefix(Gtk.Image(icon_name='view-refresh-symbolic'))
        group = Adw.PreferencesGroup(title='统计说明')
        body.append(group)
        row(group, '统计时区', self.tz)
        row(group, '数据来源', '本机 Codex 用量记录，含已归档会话、子代理和自动审查。未落盘或其他设备的记录可能缺失。')
        row(group, '计数方式', '缓存命中已计入输入，推理已计入输出。明细中的会话合并同一根会话下的线程。')
        row(group, '本地存储', '索引与偏好仅保存在本机。关闭窗口即停止窗口刷新，已有的后台任务独立运行。')

    def details(self):
        header, body = self.page('details', '用量明细')
        self.export_btn = button('document-save-symbolic', '导出 CSV', self.export)
        header.pack_end(self.export_btn)
        group = Adw.PreferencesGroup()
        body.append(group)
        self.grouping = choice(group, '分组方式', [usage.TITLES[x] for x in model.GROUPS], 0, self.group)
        self.results = stack(14)
        body.append(self.results)

    def group(self, index):
        self.dimension = model.GROUPS[index]
        self.limit = 12
        self.draw_details()

    def more(self):
        self.limit += 24
        self.draw_details()

    def build_prices(self):
        _, body = self.page('prices', 'API 等价估算')
        self.prices = stack(16)
        body.append(self.prices)
        group = Adw.PreferencesGroup(title='计价方式', description='按 '+usage.PRICE_DATE+' 的标准单价估算，不代表账单或套餐余额。')
        body.append(group)
        row(group, '按用量增量计价', '从输入中扣除缓存命中与写入后，分别计价。缓存写入按 30 分钟保留期估算。')
        row(group, '长上下文', '单次输入超过 272,000 tokens 时，输入与缓存按 2 倍、输出按 1.5 倍估算。')
        row(group, '估算范围', '仅计算有报价且分项完整的记录，不含工具调用、加速档、地区附加费或折扣。')

    def draw_details(self):
        if self.snapshot is None:
            return
        tag = self.nav.get_visible_page_tag()
        if tag not in ('details', 'prices'):
            return
        price_view = tag == 'prices'
        container = self.prices if price_view else self.results
        while child := container.get_first_child():
            container.remove(child)
        by = 'model' if price_view else self.dimension
        items = usage.summary(self.rows, by, 0)
        heading = model.PERIODS[self.period]+' · '+f'{len(items):,} 项'
        if price_view:
            heading = model.PERIODS[self.period]+' · '+model.price(self.amount)
        group = Adw.PreferencesGroup(title=heading)
        container.append(group)
        self.export_btn.set_sensitive(bool(items))
        if not items:
            row(group, '此时段暂无用量')
        for item in (items if price_view else items[:self.limit]):
            name = item['name']
            if price_view:
                rates = usage.RATES.get(name)
                sub = f"{item['total']:,} tokens"
                if rates:
                    sub += ' · 每百万 tokens 的美元单价\n输入 {}   缓存命中 {}   写入 {}   输出 {}'.format(
                        *(f'{n/1000:g}' for n in rates))
                if item['unpriced_tokens']:
                    sub += f"\n{item['unpriced_tokens']:,} tokens 未计价"
                _, amount = row(group, name, sub)
                amount.set_text(model.price(item))
            else:
                details = f"输入 {item['input']:,}   ·   输出 {item['output']:,}\nAPI 等价估算 {usage.money(item)}"
                detail, value = row(group, name, details)
                detail.set_title_lines(2)
                detail.set_tooltip_text(name)
                value.set_text(f"{item['total']:,}")
        if not price_view and len(items) > self.limit:
            more = Gtk.Button(label=f'显示更多（还有 {len(items)-self.limit:,} 项）', halign=Gtk.Align.CENTER)
            more.connect('clicked', lambda _: self.more())
            container.append(more)

    def export(self):
        by, rows, start, end = self.dimension, self.rows, self.start, self.end
        dialog = Gtk.FileDialog(title='导出用量明细', initial_name=f'刻度-{usage.TITLES[by]}-{start}-{end}.csv')
        def save(dialog, result):
            try:
                target = dialog.save_finish(result).get_path()
                if not target:
                    self.toast('请选择本机文件夹')
                    return
                model.export_csv(target, rows, by, start, end)
                self.toast('已导出用量明细')
            except GLib.Error as exc:
                if not exc.matches(Gtk.dialog_error_quark(), Gtk.DialogError.DISMISSED):
                    self.toast('未能导出文件')
            except FileExistsError:
                self.toast('同名文件已存在，请换一个文件名')
            except OSError:
                self.toast('未能写入文件，请检查目录权限')
        dialog.save(self.window, None, save)

    def preference(self, key, value):
        self.prefs[key] = value
        if key == 'appearance':
            self.get_style_manager().set_color_scheme(SCHEMES[value])
        if key == 'auto':
            self.schedule()
        try:
            model.save_preferences(self.pref_path, self.prefs)
        except (OSError, ValueError):
            self.toast('偏好未能保存，本次打开仍然有效')

    def toast(self, text):
        self.overlay.add_toast(Adw.Toast(title=text, timeout=2))

    def schedule(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = None
        if self.window and self.prefs['auto']:
            self.timer = GLib.timeout_add_seconds(15*60, self.tick)

    def tick(self):
        if self.window and self.window.get_mapped():
            surface = self.window.get_surface()
            if not surface.get_state() & Gdk.ToplevelState.MINIMIZED:
                self.refresh()
        return GLib.SOURCE_CONTINUE

    def closing(self, *_):
        self.window = None
        self.schedule()
        return False

    def shortcut(self, _, key, _code, mods):
        if mods & Gdk.ModifierType.CONTROL_MASK:
            if key == Gdk.KEY_r:
                self.refresh(True)
                return True
            if key == Gdk.KEY_comma and self.nav.get_visible_page_tag() == 'overview':
                self.nav.push_by_tag('preferences')
                return True
            if key == Gdk.KEY_w:
                self.window.close()
                return True
        return False

    def select_period(self, widget, _):
        self.period = widget.get_active_name()
        self.limit = 12
        if self.snapshot:
            self.draw()

    def refresh(self, manual=False):
        if self.busy:
            return
        self.busy = True
        self.refresh_btn.set_sensitive(False)
        self.sync_row.set_sensitive(False)
        if manual:
            self.title_widget.set_subtitle('正在刷新…')
        def work():
            try:
                snapshot = model.scan(self.home, self.folder, self.tz,reuse=not manual)
            except Exception as error:
                # Do not expose log paths or session identifiers in a notification.
                GLib.idle_add(self.finished, None, manual, type(error).__name__)
            else:
                GLib.idle_add(self.finished, snapshot, manual, '')
        threading.Thread(target=work, daemon=True).start()

    def finished(self, snapshot, manual, error):
        self.busy = False
        if not self.window:
            return GLib.SOURCE_REMOVE
        self.refresh_btn.set_sensitive(True)
        self.sync_row.set_sensitive(True)
        if error:
            last = self.snapshot['as_of'][11:19] if self.snapshot else ''
            self.title_widget.set_subtitle('刷新失败' + (' · 上次更新 '+last if last else ''))
            self.sync_row.set_subtitle('未能更新用量，请重试')
            self.toast('读取本机记录失败 · '+error)
            return GLib.SOURCE_REMOVE
        self.snapshot = snapshot
        self.schedule()
        self.draw_quality()
        self.cost.set_sensitive(True)
        self.details_row.set_sensitive(True)
        self.draw()
        if manual:
            self.toast('用量已更新')
        return GLib.SOURCE_REMOVE

    def draw(self):
        self.amount, self.rows, self.start, self.end = model.selected(self.snapshot, self.period)
        item = self.amount
        stamp = self.snapshot['as_of']
        self.title_widget.set_subtitle(stamp[11:19]+' 更新')
        self.sync_row.set_subtitle('上次更新 '+stamp[:19].replace('T', ' '))
        warnings = self.snapshot['warnings']
        self.notice.set_text('，'.join(warnings))
        self.notice.set_visible(bool(warnings))
        self.sessions.set_text(f"{item['sessions']:,} 个会话")
        self.total.set_text(f"{item['total']:,}")
        bars = model.trend(self.rows, self.start, self.end)
        self.chart.set_bars(bars)
        self.axis[0].set_text(bars[0][0].split(' – ')[0])
        self.axis[2].set_text(bars[-1][0].split(' – ')[-1])
        self.price.set_text(model.price(item))
        missing = item['unpriced_tokens']
        self.cost.set_subtitle((f'{missing:,} tokens 未计价' if missing else '美元标准价')+' · 非实际账单')
        self.inputs.set_text(f"{item['input']:,}")
        self.input_row.set_subtitle(f"其中缓存命中 {item['cached']:,}")
        self.outputs.set_text(f"{item['output']:,}")
        self.output_row.set_subtitle(f"其中推理 {item['reasoning']:,}")
        rate = item['cached']/item['input'] if item['input'] else 0
        self.progress.set_fraction(rate)
        self.rate.set_text(f'{rate:.1%}' if item['input'] else '—')
        self.net.set_text(f"{item['excluding_cache']:,}")
        self.draw_details()


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description='打开刻度的独立设置窗口')
    parser.add_argument('--home', type=Path, default=Path(os.environ.get('CODEX_HOME') or Path.home()/'.codex'))
    parser.add_argument('--dir', type=Path, default=Path(GLib.get_user_data_dir())/APP_ID)
    parser.add_argument('--tz', default=os.environ.get('TZ') or 'America/New_York')
    opts = parser.parse_args()
    GLib.set_prgname(APP_ID)
    GLib.set_application_name('刻度 · Codex 用量')
    return Meter(opts.home.expanduser().resolve(), opts.dir.expanduser().resolve(), opts.tz).run([APP_ID])


if __name__ == '__main__':
    raise SystemExit(main())
