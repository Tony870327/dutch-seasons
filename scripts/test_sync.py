
import unittest

from sync_sheets import (
    convert,
    validate_master,
    validate_edition,
    FESTIVAL_HEADERS,
    EDITION_HEADERS
)


class SyncValidationTests(unittest.TestCase):

    def setUp(self):
        self.master_row = [
            'F02-03',
            'Lampegat',
            '恩荷芬嘉年華',
            'Eindhoven Carnival',
            'Eindhoven',
            'Noord-Brabant',
            '2–3月',
            'festival',
            '傳統與民俗,地方特色慶典',
            'https://example.org',
            'Annual carnival'
        ]

        self.edition_row = [
            'F02-03-2027',
            'F02-03',
            '恩荷芬嘉年華',
            '2027',
            'https://example.org',
            '2027 官方已確認',
            '',
            '',
            '2026-12-14',
            '已確認',
            '',
            '2027-02-05',
            '2027-02-09',
            'confirmed',
            '',
            '',
            '遊行',
            'Parade',
            '中文備註',
            'English note',
            'Core carnival dates'
        ]

    def master(self):
        return validate_master(self.master_row, 2)

    def edition(self):
        return validate_edition(
            self.edition_row,
            self.master(),
            2
        )

    def convert_rows(self, editions=None, masters=None):
        if editions is None:
            editions = [self.edition_row]

        if masters is None:
            masters = [self.master_row]

        return convert(
            [FESTIVAL_HEADERS] + masters,
            [EDITION_HEADERS] + editions
        )

    def test_approved_row(self):
        item = self.edition()

        self.assertEqual(item['id'], 'F02-03-2027')
        self.assertEqual(item['festivalId'], 'F02-03')
        self.assertEqual(item['year'], 2027)
        self.assertEqual(item['start'], '2027-02-05')
        self.assertEqual(item['end'], '2027-02-09')
        self.assertEqual(item['highlightEn'], 'Parade')
        self.assertEqual(item['zh'], '恩荷芬嘉年華')

    def test_bad_date_rejected(self):
        self.edition_row[11] = '2027-02-30'

        with self.assertRaises(ValueError):
            self.edition()

    def test_missing_english_rejected(self):
        self.edition_row[19] = ''

        with self.assertRaises(ValueError):
            self.edition()

    def test_new_approved_id_allowed(self):
        self.master_row[0] = 'F06-03'
        self.edition_row[0] = 'F06-03-2027'
        self.edition_row[1] = 'F06-03'

        self.assertEqual(
            self.edition()['id'],
            'F06-03-2027'
        )

    def test_unapproved_excluded(self):
        pending = self.edition_row.copy()
        pending[0] = 'F02-03-2028'
        pending[3] = '2028'
        pending[9] = '待審核'
        pending[11] = ''
        pending[12] = ''

        items = self.convert_rows(
            [self.edition_row, pending]
        )

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['year'], 2027)

    def test_no_approved_editions_rejected(self):
        self.edition_row[9] = '待審核'

        with self.assertRaises(ValueError):
            self.convert_rows()

    def test_weekly_rules(self):
        self.edition_row[13] = 'weeklyFri'
        self.edition_row[14] = 'FRI;TUE@07-08'

        rules = self.edition()['weeklyRules']

        self.assertEqual(len(rules), 2)
        self.assertEqual(rules[0]['weekday'], 'FRI')
        self.assertEqual(rules[1]['weekday'], 'TUE')
        self.assertEqual(rules[1]['months'], [7, 8])

    def test_seasonal_without_dates(self):
        self.master_row[0] = 'S03-03'
        self.master_row[7] = 'seasonal'

        self.edition_row[0] = 'S03-03-2027'
        self.edition_row[1] = 'S03-03'
        self.edition_row[11:16] = [
            '',
            '',
            'seasonal',
            '',
            '3,4'
        ]

        item = self.edition()

        self.assertEqual(item['seasonMonths'], [3, 4])
        self.assertEqual(item['start'], '')
        self.assertEqual(item['end'], '')

    def test_multiple_years_same_festival(self):
        previous = self.edition_row.copy()

        previous[0] = 'F02-03-2026'
        previous[3] = '2026'
        previous[11] = '2026-02-14'
        previous[12] = '2026-02-17'
        previous[13] = 'historical'

        items = self.convert_rows(
            [self.edition_row, previous]
        )

        self.assertEqual(len(items), 2)

        self.assertEqual(
            [item['year'] for item in items],
            [2026, 2027]
        )

        self.assertEqual(
            items[0]['festivalId'],
            items[1]['festivalId']
        )

        self.assertNotEqual(
            items[0]['id'],
            items[1]['id']
        )

    def test_cross_year_event(self):
        self.edition_row[0] = 'F02-03-2026'
        self.edition_row[3] = '2026'
        self.edition_row[11] = '2026-11-26'
        self.edition_row[12] = '2027-01-17'

        item = self.edition()

        self.assertEqual(item['year'], 2026)
        self.assertEqual(item['start'], '2026-11-26')
        self.assertEqual(item['end'], '2027-01-17')

    def test_duplicate_edition_rejected(self):
        with self.assertRaises(ValueError):
            self.convert_rows([
                self.edition_row,
                self.edition_row.copy()
            ])

    def test_duplicate_master_rejected(self):
        with self.assertRaises(ValueError):
            self.convert_rows(
                masters=[
                    self.master_row,
                    self.master_row.copy()
                ]
            )

    def test_unknown_festival_rejected(self):
        self.edition_row[0] = 'F99-99-2027'
        self.edition_row[1] = 'F99-99'

        with self.assertRaises(ValueError):
            self.convert_rows()

    def test_year_mismatch_rejected(self):
        self.edition_row[11] = '2026-02-05'
        self.edition_row[12] = '2026-02-09'

        with self.assertRaises(ValueError):
            self.edition()

    def test_invalid_edition_id_rejected(self):
        self.edition_row[0] = 'F02-03-2028'

        with self.assertRaises(ValueError):
            self.edition()

    def test_chinese_name_mismatch_rejected(self):
        self.edition_row[2] = '錯誤的節慶名稱'

        with self.assertRaises(ValueError):
            self.edition()

    def test_empty_display_name_uses_master(self):
        self.edition_row[2] = ''

        self.assertEqual(
            self.edition()['zh'],
            '恩荷芬嘉年華'
        )

    def test_reversed_date_range_rejected(self):
        self.edition_row[11] = '2027-02-10'

        with self.assertRaises(ValueError):
            self.edition()

    def test_incomplete_date_range_rejected(self):
        self.edition_row[12] = ''

        with self.assertRaises(ValueError):
            self.edition()

    def test_invalid_source_url_rejected(self):
        self.edition_row[4] = 'http://example.org'

        with self.assertRaises(ValueError):
            self.edition()

    def test_missing_bilingual_highlight_rejected(self):
        self.edition_row[17] = ''

        with self.assertRaises(ValueError):
            self.edition()

    def test_invalid_weekly_rule_rejected(self):
        self.edition_row[13] = 'weeklyFri'
        self.edition_row[14] = 'INVALID'

        with self.assertRaises(ValueError):
            self.edition()

    def test_invalid_seasonal_month_rejected(self):
        self.edition_row[13] = 'seasonal'
        self.edition_row[15] = '3,13'

        with self.assertRaises(ValueError):
            self.edition()

    def test_unexpected_master_headers_rejected(self):
        with self.assertRaises(ValueError):
            convert(
                [['wrong_header'], self.master_row],
                [EDITION_HEADERS, self.edition_row]
            )

    def test_unexpected_edition_headers_rejected(self):
        with self.assertRaises(ValueError):
            convert(
                [FESTIVAL_HEADERS, self.master_row],
                [['wrong_header'], self.edition_row]
            )

    def test_invalid_approved_row_blocks_batch(self):
        invalid = self.edition_row.copy()

        invalid[0] = 'F02-03-2028'
        invalid[3] = '2028'
        invalid[11] = '2028-02-30'
        invalid[12] = '2028-03-02'

        with self.assertRaises(ValueError):
            self.convert_rows([
                self.edition_row,
                invalid
            ])


if __name__ == '__main__':
    unittest.main()
