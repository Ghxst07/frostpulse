"""Four demo personas.

Everything here is SIMULATED. Baselines are in the range reported for adults in
public wearable studies (e.g. resting HR ~60-75 bpm, RMSSD HRV widely spread),
but the cold / smog sensitivities are our own assumptions, set by judgment.
"""
from dataclasses import dataclass, field
import math


@dataclass(frozen=True)
class Persona:
    user_id: str
    name: str
    story: str
    profile: dict = field(default_factory=dict)  # used by the scorer (age, flags)

    # long-run personal means
    hr: float = 65.0          # resting heart rate, bpm
    hrv_ms: float = 50.0      # RMSSD, ms (modelled on a log scale)
    sbp: float = 120.0        # morning systolic BP, mmHg
    dbp: float = 78.0
    sleep: float = 7.0        # hours

    # day-to-day spread WITHIN this person
    hr_sd: float = 2.0
    hrv_ln_sd: float = 0.12
    sbp_sd: float = 5.0
    dbp_sd: float = 3.5
    sleep_sd: float = 0.7

    # response per unit of "cold load" and "smog load" (see generator.py)
    cold_hr: float = 0.0        # bpm
    cold_sbp: float = 0.0       # mmHg
    cold_hrv_ln: float = 0.0    # drop in ln(HRV)
    smog_hr: float = 0.0
    smog_sbp: float = 0.0
    smog_hrv_ln: float = 0.0

    poor_sleep_prob: float = 0.08   # chance of a bad night on any day (non-weather "false alarm" source)

    @property
    def hrv_ln(self) -> float:
        return math.log(self.hrv_ms)


PERSONAS = [
    Persona(
        user_id="riya_25", name="Riya, 25",
        story="Healthy and fit. Reacts only mildly to cold or smog.",
        profile={"age": 25, "hypertension": False, "smoker": False},
        hr=61, hrv_ms=70, sbp=112, dbp=72, sleep=7.6,
        hr_sd=2.0, hrv_ln_sd=0.12, sbp_sd=4.0, dbp_sd=3.0, sleep_sd=0.6,
        cold_hr=0.3, cold_sbp=0.4, cold_hrv_ln=0.012,
        smog_hr=0.2, smog_sbp=0.2, smog_hrv_ln=0.02,
        poor_sleep_prob=0.06,
    ),
    Persona(
        user_id="suresh_60", name="Suresh, 60",
        story="Treated hypertension. Blood pressure and heart rate climb sharply in cold.",
        profile={"age": 60, "hypertension": True, "smoker": False},
        hr=74, hrv_ms=28, sbp=144, dbp=90, sleep=6.4,
        hr_sd=2.6, hrv_ln_sd=0.15, sbp_sd=6.5, dbp_sd=4.0, sleep_sd=0.8,
        cold_hr=1.5, cold_sbp=3.5, cold_hrv_ln=0.07,
        smog_hr=0.6, smog_sbp=1.0, smog_hrv_ln=0.05,
        poor_sleep_prob=0.10,
    ),
    Persona(
        user_id="anil_45", name="Anil, 45",
        story="Smoker with borderline BP. Most sensitive to smog.",
        profile={"age": 45, "hypertension": False, "smoker": True},
        hr=76, hrv_ms=34, sbp=128, dbp=83, sleep=6.6,
        hr_sd=2.5, hrv_ln_sd=0.14, sbp_sd=5.0, dbp_sd=3.5, sleep_sd=0.8,
        cold_hr=1.2, cold_sbp=2.2, cold_hrv_ln=0.05,
        smog_hr=2.0, smog_sbp=2.5, smog_hrv_ln=0.20,
        poor_sleep_prob=0.12,
    ),
    Persona(
        user_id="meera_52", name="Meera, 52",
        story="Non-responder: moderately elevated baseline but barely reacts to weather.",
        profile={"age": 52, "hypertension": False, "smoker": False},
        hr=66, hrv_ms=45, sbp=126, dbp=80, sleep=7.0,
        hr_sd=2.2, hrv_ln_sd=0.13, sbp_sd=5.0, dbp_sd=3.5, sleep_sd=0.7,
        cold_hr=0.1, cold_sbp=0.2, cold_hrv_ln=0.005,
        smog_hr=0.1, smog_sbp=0.1, smog_hrv_ln=0.01,
        poor_sleep_prob=0.08,
    ),
]
