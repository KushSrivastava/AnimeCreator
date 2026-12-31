"""All stages from pages to film, in order. Importing this module makes them known to `stages`"""
from animecreator import ingest, stages
from animecreator.art import stage as art
from animecreator.read import stage as read
from animecreator.sound import voice
from animecreator.story import cast, script

ORDER = (ingest.STAGE, read.STAGE, cast.STAGE, script.STAGE, voice.STAGE, art.STAGE)
stages.STAGES.update({stage.name: stage for stage in ORDER})
