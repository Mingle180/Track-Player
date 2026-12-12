import unittest

import trackplayer_web as web

BASE_CSS = web._asset_text('base.css')
APP_JS = web._asset_text('app.js')

REQUIRED_IDS = (
    'adv-bd', 'adv-toggle', 'app', 'callout-root', 'chip', 'clear', 'coord', 'dclear',
    'dev-name', 'dev-sk', 'dev-udid', 'devhint', 'device', 'device-card', 'draw',
    'draw-badge', 'drawhint', 'duration', 'duse', 'empty-draw', 'empty-upload', 'file',
    'file-block', 'follow', 'font-btn', 'gcj', 'log', 'log-bd', 'log-clear', 'log-copy',
    'log-scroll', 'log-toggle', 'map', 'map-dim', 'map-empty', 'map-loading',
    'map-toolbar', 'map-wrap', 'menu-btn', 'page', 'page-sub', 'page-title', 'pause',
    'play', 'preset', 'progress', 'progress-bar', 'progress-label', 'refresh', 'repeat',
    'scale', 'scale-unit', 'scrim', 'sec-log', 'sec-look', 'sec-map', 'sec-play',
    'seg-scale', 'seg-speed', 'side', 'speed', 'speed-unit', 'sr-status', 'status',
    'stop', 'summary', 'theme-btn', 'toast-root', 'udid-copy', 'undo', 'upload-meta',
    'upload-name',
)
HTML_BUDGET = 80 * 1024


class WebRedLineTest(unittest.TestCase):
    def test_range_and_tiles_controls_are_present(self):
        for element in ('clip-start', 'clip-end', 'clip-play', 'clip-save', 'tile-retry', 'tile-notice', 'tile-mode'):
            self.assertIn(f'id="{element}"', web.INDEX_HTML)

    def test_initial_map_assets_are_local(self):
        for asset in ('leaflet.css', 'leaflet.js'):
            self.assertIn(f'"/assets/leaflet/{asset}"', web.INDEX_HTML)
        self.assertNotRegex(web.INDEX_HTML, r'<(?:script|link)\b[^>]+(?:src|href)="https?://')
    def test_map_workspace_has_a_single_track_picker(self):
        self.assertIn('class="workspace"', web.INDEX_HTML)
        self.assertIn('<dialog id="track-dialog"', web.INDEX_HTML)
        self.assertIn('id="choose-track"', web.INDEX_HTML)
        self.assertIn('id="lib-search"', web.INDEX_HTML)

    def test_embedded_page_has_no_emoji(self):
        self.assertNotRegex(web.INDEX_HTML, '[\ufe0f\U0001f300-\U0001faff\u26a0\u26d4\u270f]')

    def test_library_panel_and_navigation_are_present(self):
        for name in ('sec-lib', 'lib-refresh', 'lib-save', 'lib-update', 'lib-list'):
            self.assertIn(f'id="{name}"', web.INDEX_HTML)
        self.assertIn('data-spy="sec-lib"', web.INDEX_HTML)

    def test_all_existing_ids_preserved(self):
        for i in REQUIRED_IDS:
            self.assertIn(f'id="{i}"', web.INDEX_HTML, f'lost id {i}')

    def test_extracted_styles_and_script_are_loaded(self):
        for name in ('app.js', 'base.css'):
            self.assertIn('/assets/' + name, web.INDEX_HTML)
            self.assertIn(name, web.STATIC_FILES)

    def test_html_size_budget(self):
        self.assertLessEqual(len(web.INDEX_HTML.encode('utf-8')), HTML_BUDGET)

    def test_map_stacking_context_fix_present(self):
        self.assertIn('#map{position:relative;z-index:0', BASE_CSS)

    def test_number_spinners_hidden(self):
        self.assertIn('::-webkit-inner-spin-button', BASE_CSS)
        self.assertIn('-moz-appearance:textfield', BASE_CSS)

    def test_amap_subdomains_not_regressed(self):
        self.assertIn("subdomains:'1234'", web.MAP_JS)

    def test_global_map_can_be_selected_and_uses_attributed_tiles(self):
        self.assertIn('id="tile-provider"', web.INDEX_HTML)
        self.assertIn('https://tile.openstreetmap.org/{z}/{x}/{y}.png', web.MAP_JS)
        self.assertIn('https://www.openstreetmap.org/copyright', web.MAP_JS)

    def test_satellite_hybrid_exposes_a_key_setting_and_attribution(self):
        self.assertIn('<option value="satellite">全球卫星混合图</option>', web.INDEX_HTML)
        self.assertIn('for="satellite-key"', web.INDEX_HTML)
        self.assertIn('id="satellite-key" type="password"', web.INDEX_HTML)
        self.assertIn('https://api.maptiler.com/maps/hybrid-v4/256/{z}/{x}/{y}.jpg', web.MAP_JS)
        self.assertIn('https://www.maptiler.com/copyright/', web.MAP_JS)

    def test_pos_note_stays_removed(self):
        self.assertNotIn('pos-note', web.INDEX_HTML)

    def test_windows_port_reuse_refused(self):
        self.assertFalse(web._HTTPServer.allow_reuse_address)

    def test_script_block_ids_present(self):
        for i in ('sec-script', 'script-toggle', 'script-bd', 'script-on', 'script-body',
                  'leg-move', 'leg-stay', 'leg-pick', 'script-total', 'legs', 'script-hint'):
            self.assertIn(f'id="{i}"', web.INDEX_HTML)

    def test_script_nav_link_present(self):
        self.assertIn('data-spy="sec-script"', web.INDEX_HTML)

    def test_pick_mode_wired(self):
        self.assertIn('function setPicking(', APP_JS)
        self.assertIn('/api/script/project', APP_JS)
        self.assertIn('if (picking) pickLeg(', APP_JS)


if __name__ == '__main__':
    unittest.main()
