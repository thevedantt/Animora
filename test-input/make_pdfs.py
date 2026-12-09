"""Builds the test PDFs in this folder. Run: python make_pdfs.py (needs reportlab: pip install reportlab)."""
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

HERE = Path(__file__).parent
ss = getSampleStyleSheet()
H1, H2, P = ss["Title"], ss["Heading2"], ss["BodyText"]


def build(name, title, flow):
    doc = SimpleDocTemplate(str(HERE / name), pagesize=A4, title=title, author="Animora test",
                            leftMargin=2 * cm, rightMargin=2 * cm, topMargin=2 * cm, bottomMargin=2 * cm)
    doc.build(flow)


def table(rows):
    t = Table(rows, hAlign="LEFT")
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, "#888888"),
                           ("BACKGROUND", (0, 0), (-1, 0), "#dddddd"),
                           ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold")]))
    return t


# 1. The main test: dates (timeline), numbers (chart/stat), places (map), steps (flow), a comparison.
moon = [
    Paragraph("Chandrayaan-3: How India Landed Near the Moon's South Pole", H1),
    Paragraph("A short briefing on the Indian Space Research Organisation (ISRO) lunar programme.", P),

    Paragraph("1. Why the south pole matters", H2),
    Paragraph("The Moon's south polar region has craters that never see sunlight. Scientists believe these "
              "permanently shadowed craters may hold water ice. Water could one day give astronauts drinking "
              "water, oxygen and even rocket fuel, so the region is a key target for future Moon bases.", P),

    Paragraph("2. Three missions, one goal", H2),
    Paragraph("India has sent three Chandrayaan missions to the Moon. Each one learned from the last.", P),
    table([["Mission", "Launch date", "Outcome"],
           ["Chandrayaan-1", "22 October 2008", "Orbiter; its instruments found evidence of water on the Moon"],
           ["Chandrayaan-2", "22 July 2019", "Orbiter still working; Vikram lander crashed in September 2019"],
           ["Chandrayaan-3", "14 July 2023", "Soft landing near the south pole on 23 August 2023"]]),
    Spacer(1, 8),

    Paragraph("3. The journey, step by step", H2),
    Paragraph("Step 1: An LVM3 rocket launched the spacecraft from the Satish Dhawan Space Centre at "
              "Sriharikota, Andhra Pradesh, on 14 July 2023.", P),
    Paragraph("Step 2: The spacecraft circled Earth several times, raising its orbit with each engine burn.", P),
    Paragraph("Step 3: It entered lunar orbit on 5 August 2023.", P),
    Paragraph("Step 4: The Vikram lander separated from the propulsion module on 17 August 2023.", P),
    Paragraph("Step 5: Vikram landed on 23 August 2023 at about 6:04 pm Indian time. The mission was "
              "controlled from ISRO's centre in Bengaluru.", P),

    Paragraph("4. Who has landed on the Moon", H2),
    Paragraph("With this landing India became the fourth country to make a soft landing on the Moon, after the "
              "Soviet Union, the United States and China, and the first to land near the south pole.", P),

    Paragraph("5. Lander and rover compared", H2),
    table([["", "Vikram (lander)", "Pragyan (rover)"],
           ["Job", "Land safely, study the ground it sits on", "Drive around and analyse the soil"],
           ["Moves?", "No", "Yes, on six wheels"],
           ["Power", "Solar panels", "Solar panel"]]),
    Spacer(1, 8),
    Paragraph("Pragyan drove about 100 metres. Its instruments confirmed sulphur in the lunar soil near the "
              "south pole. Both were designed to work for one lunar day, about 14 Earth days, because they "
              "could not survive the freezing lunar night.", P),

    Paragraph("6. The cost", H2),
    Paragraph("Chandrayaan-3 cost about 615 crore rupees, which is far less than many space missions and even "
              "less than the budget of some big films.", P),

    Paragraph("7. Legacy", H2),
    Paragraph("The landing spot was named Shiv Shakti Point, and India now marks 23 August as National Space "
              "Day. The mission showed that careful engineering, learned partly from the Chandrayaan-2 failure, "
              "can achieve a world first on a modest budget.", P),
]
build("chandrayaan3-briefing.pdf", "Chandrayaan-3 Briefing", moon)

# 2. Error case: almost no text, should be refused with "too little readable text".
build("too-little-text.pdf", "Empty", [Paragraph("Hello.", P)])
print("built:", *sorted(p.name for p in HERE.glob("*.pdf")))
