"""Generate PDF from dataset collection guide with current training results."""
from fpdf import FPDF

class PDF(FPDF):
    def header(self):
        self.set_font('Helvetica', 'B', 10)
        self.set_text_color(100, 100, 100)
        self.cell(0, 8, 'RiverLevel - Pool Detection', align='R')
        self.ln(12)

    def footer(self):
        self.set_y(-15)
        self.set_font('Helvetica', '', 8)
        self.set_text_color(150, 150, 150)
        self.cell(0, 10, f'Page {self.page_no()}/{{nb}}', align='C')

    def section_title(self, text):
        self.set_font('Helvetica', 'B', 14)
        self.set_text_color(15, 23, 42)
        self.ln(4)
        self.cell(0, 10, text)
        self.ln(10)
        self.set_draw_color(37, 99, 235)
        self.set_line_width(0.6)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(4)

    def sub_title(self, text):
        self.set_font('Helvetica', 'B', 11)
        self.set_text_color(30, 41, 59)
        self.ln(2)
        self.cell(0, 8, text)
        self.ln(8)

    def body_text(self, text):
        self.set_font('Helvetica', '', 10)
        self.set_text_color(51, 65, 85)
        self.multi_cell(0, 5.5, text)
        self.ln(2)

    def bullet(self, text):
        self.set_font('Helvetica', '', 10)
        self.set_text_color(51, 65, 85)
        x = self.get_x()
        self.cell(6, 5.5, '-')
        self.multi_cell(0, 5.5, text)
        self.ln(1)

    def add_table(self, headers, rows, col_widths=None):
        if col_widths is None:
            usable = self.w - self.l_margin - self.r_margin
            col_widths = [usable / len(headers)] * len(headers)

        self.set_font('Helvetica', 'B', 9)
        self.set_fill_color(37, 99, 235)
        self.set_text_color(255, 255, 255)
        for i, h in enumerate(headers):
            self.cell(col_widths[i], 7, h, border=1, fill=True, align='C')
        self.ln()

        self.set_font('Helvetica', '', 9)
        self.set_text_color(30, 41, 59)
        fill = False
        for row in rows:
            if self.get_y() > 265:
                self.add_page()
            if fill:
                self.set_fill_color(241, 245, 249)
            else:
                self.set_fill_color(255, 255, 255)
            max_h = 7
            for i, cell in enumerate(row):
                self.cell(col_widths[i], max_h, str(cell), border=1, fill=True)
            self.ln()
            fill = not fill
        self.ln(3)


pdf = PDF()
pdf.alias_nb_pages()
pdf.set_auto_page_break(auto=True, margin=20)
pdf.add_page()

# Title
pdf.set_font('Helvetica', 'B', 20)
pdf.set_text_color(15, 23, 42)
pdf.cell(0, 12, 'Dataset Collection Guide')
pdf.ln(10)
pdf.set_font('Helvetica', '', 11)
pdf.set_text_color(100, 116, 139)
pdf.cell(0, 7, 'Pool Water Level Detection - Training Progress Report (Day 4)')
pdf.ln(14)

# Dataset Summary
pdf.section_title('Current Dataset Summary')
pdf.sub_title('Camera 2 - A4Tech PK-910H (USB)')
pdf.add_table(
    ['Class', 'Day 1-3', 'Day 4', 'Total', 'Display'],
    [
        ['EMPTY', '237', '-', '237', '0 ft'],
        ['NORMAL', '660', '-', '660', '0-1 ft'],
        ['WARNING', '354', '+1,561', '1,915', '1-2 ft'],
        ['CRITICAL', '366', '+1,330', '1,696', '2-3 ft'],
        ['OVERFLOW', '855', '-', '855', 'OVERFLOW'],
        ['TOTAL', '2,472', '+2,891', '5,363', ''],
    ],
    [28, 25, 25, 25, 30],
)

pdf.sub_title('Camera 1 - Uniarch Uho-P1A-M3F4D (RTSP)')
pdf.add_table(
    ['Class', 'Day 1-3', 'Day 4', 'Total', 'Display'],
    [
        ['EMPTY', '630', '-', '630', '0.00 m'],
        ['NORMAL', '675', '-', '675', '1.00 m'],
        ['WARNING', '750', '+1,505', '2,255', '2.00 m'],
        ['CRITICAL', '459', '+1,554', '2,013', '3.00 m'],
        ['OVERFLOW', '690', '-', '690', '4.00 m'],
        ['TOTAL', '3,204', '+3,059', '6,263', ''],
    ],
    [28, 25, 25, 25, 30],
)

# Camera 2 Training Results
pdf.section_title('Camera 2 Training Results (After Day 4)')
pdf.sub_title('Confusion Matrix')
pdf.add_table(
    ['Actual \\ Pred', 'EMPTY', 'NORMAL', 'WARNING', 'CRITICAL', 'OVERFLOW'],
    [
        ['EMPTY', '45', '0', '0', '0', '0'],
        ['NORMAL', '1', '129', '0', '0', '0'],
        ['WARNING', '0', '0', '332', '21', '27'],
        ['CRITICAL', '0', '0', '58', '241', '12'],
        ['OVERFLOW', '0', '0', '35', '9', '162'],
    ],
    [28, 22, 22, 28, 28, 28],
)

pdf.sub_title('Per-Class Metrics')
pdf.add_table(
    ['Class', 'Precision', 'Recall', 'F1-Score', 'Support'],
    [
        ['EMPTY', '0.978', '1.000', '0.989', '45'],
        ['NORMAL', '1.000', '0.992', '0.996', '130'],
        ['WARNING', '0.781', '0.874', '0.825', '380'],
        ['CRITICAL', '0.889', '0.775', '0.828', '311'],
        ['OVERFLOW', '0.806', '0.786', '0.796', '206'],
    ],
    [28, 30, 30, 30, 25],
)

pdf.set_font('Helvetica', 'B', 12)
pdf.set_text_color(37, 99, 235)
pdf.cell(0, 8, 'Camera 2 Overall Accuracy: 84.8%')
pdf.ln(10)

# Camera 1 Training Results
pdf.section_title('Camera 1 Training Results (After Day 4)')
pdf.sub_title('Confusion Matrix')
pdf.add_table(
    ['Actual \\ Pred', 'EMPTY', 'NORMAL', 'WARNING', 'CRITICAL', 'OVERFLOW'],
    [
        ['EMPTY', '120', '0', '0', '0', '0'],
        ['NORMAL', '0', '158', '0', '0', '0'],
        ['WARNING', '0', '10', '366', '0', '90'],
        ['CRITICAL', '0', '0', '20', '343', '9'],
        ['OVERFLOW', '0', '1', '8', '28', '99'],
    ],
    [28, 22, 22, 28, 28, 28],
)

pdf.sub_title('Per-Class Metrics')
pdf.add_table(
    ['Class', 'Precision', 'Recall', 'F1-Score', 'Support'],
    [
        ['EMPTY', '1.000', '1.000', '1.000', '120'],
        ['NORMAL', '0.935', '1.000', '0.966', '158'],
        ['WARNING', '0.929', '0.785', '0.851', '466'],
        ['CRITICAL', '0.925', '0.922', '0.923', '372'],
        ['OVERFLOW', '0.500', '0.728', '0.593', '136'],
    ],
    [28, 30, 30, 30, 25],
)

pdf.set_font('Helvetica', 'B', 12)
pdf.set_text_color(37, 99, 235)
pdf.cell(0, 8, 'Camera 1 Overall Accuracy: 86.7%')
pdf.ln(10)

# Before vs After Comparison
pdf.section_title('Before vs After Day 4 Comparison')
pdf.body_text('Day 4 focused on collecting more WARNING and CRITICAL images for both cameras. '
              'The additional data improved separation between these classes.')

pdf.sub_title('Camera 2 - A4Tech PK-910H (Before vs After)')
pdf.add_table(
    ['Class', 'Before F1', 'After F1', 'Change', 'Before Acc', 'After Acc'],
    [
        ['EMPTY', '1.000', '0.989', '-0.011', '', ''],
        ['NORMAL', '1.000', '0.996', '-0.004', '', ''],
        ['WARNING', '0.579', '0.825', '+0.246', '', ''],
        ['CRITICAL', '0.844', '0.828', '-0.016', '', ''],
        ['OVERFLOW', '0.764', '0.796', '+0.032', '', ''],
        ['Overall', '', '', '', '83.6%', '84.8%'],
    ],
    [25, 25, 25, 25, 25, 25],
)

pdf.sub_title('Camera 1 - Uniarch Uho-P1A-M3F4D (Before vs After)')
pdf.add_table(
    ['Class', 'Before F1', 'After F1', 'Change', 'Before Acc', 'After Acc'],
    [
        ['EMPTY', '0.996', '1.000', '+0.004', '', ''],
        ['NORMAL', '0.969', '0.966', '-0.003', '', ''],
        ['WARNING', '0.693', '0.851', '+0.158', '', ''],
        ['CRITICAL', '0.807', '0.923', '+0.116', '', ''],
        ['OVERFLOW', '0.603', '0.593', '-0.010', '', ''],
        ['Overall', '', '', '', '81.7%', '86.7%'],
    ],
    [25, 25, 25, 25, 25, 25],
)

pdf.sub_title('Key Improvements')
pdf.bullet('Cam 2 WARNING F1: 0.579 -> 0.825 (+42.5%) - biggest single improvement.')
pdf.bullet('Cam 1 WARNING F1: 0.693 -> 0.851 (+22.8%) - strong improvement.')
pdf.bullet('Cam 1 CRITICAL F1: 0.807 -> 0.923 (+14.4%) - now above 90%.')
pdf.bullet('Cam 1 Overall: 81.7% -> 86.7% (+5.0 percentage points).')
pdf.bullet('Cam 2 Overall: 83.6% -> 84.8% (+1.2 percentage points).')

pdf.sub_title('Remaining Weaknesses')
pdf.bullet('Cam 1 OVERFLOW F1 stayed at ~0.59 - needs more OVERFLOW data.')
pdf.bullet('Cam 2 OVERFLOW F1 at 0.796 - improved slightly but still weakest class.')
pdf.bullet('Cam 2 CRITICAL -> WARNING confusion (58 misclassified) persists.')
pdf.bullet('Cam 1 WARNING -> OVERFLOW confusion (90 misclassified) is a new issue.')

# Remaining Issues
pdf.section_title('Remaining Issues & Recommendations')
pdf.sub_title('Priority 1: OVERFLOW class needs more data (both cameras)')
pdf.bullet('Cam 1: OVERFLOW F1 is only 59.3% - the weakest class across both cameras.')
pdf.bullet('Cam 2: OVERFLOW F1 is 79.6% - better but still the lowest for Cam 2.')
pdf.bullet('Recommendation: Collect 500-1,000 more OVERFLOW images per camera with varied conditions.')

pdf.sub_title('Priority 2: WARNING-OVERFLOW boundary (Cam 1)')
pdf.bullet('90 WARNING samples misclassified as OVERFLOW on Cam 1 - a major confusion point.')
pdf.bullet('Recommendation: Capture clear images showing the distinction between WARNING (water at yellow) and OVERFLOW (water above all markers).')
pdf.bullet('Ensure the OVERFLOW images clearly show water spilling over, not just at high level.')

pdf.sub_title('Priority 3: CRITICAL-WARNING boundary (Cam 2)')
pdf.bullet('58 CRITICAL samples misclassified as WARNING on Cam 2.')
pdf.bullet('Recommendation: Focus captures on the exact boundary between WARNING and CRITICAL markers.')

pdf.sub_title('Priority 4: Lighting variety')
pdf.bullet('Day 4 data was captured in afternoon/evening (11am-10pm) - lacks morning (6-9am) shots.')
pdf.bullet('Night captures with IR (Cam 1) or LED (Cam 2) would further improve robustness.')

# Display Mapping
pdf.section_title('Dashboard Display Mapping')
pdf.sub_title('Camera 1 (RTSP) - Meters')
pdf.add_table(
    ['Detection', 'Level Display', 'Status Badge'],
    [
        ['EMPTY', '0.00 m', 'NORMAL (green)'],
        ['NORMAL', '1.00 m', 'NORMAL (green)'],
        ['WARNING', '2.00 m', 'WARNING (yellow)'],
        ['CRITICAL', '3.00 m', 'CRITICAL (red)'],
        ['OVERFLOW', '4.00 m', 'CRITICAL (red)'],
    ],
    [35, 45, 55],
)

pdf.sub_title('Camera 2 (USB) - Feet')
pdf.add_table(
    ['Detection', 'Level Display', 'Status Badge'],
    [
        ['EMPTY', '0 ft', 'NORMAL (green)'],
        ['NORMAL', '0-1 ft', 'NORMAL (green)'],
        ['WARNING', '1-2 ft', 'WARNING (yellow)'],
        ['CRITICAL', '2-3 ft', 'CRITICAL (red)'],
        ['OVERFLOW', 'OVERFLOW', 'CRITICAL (red)'],
    ],
    [35, 45, 55],
)

output_path = r'D:\Program\raspberrypi_backup\.local\share\Trash\files\riverlevel_dev.10\dataset_collection_guide.pdf'
pdf.output(output_path)
print(f'PDF saved: {output_path}')
