"""All stages from pages to film, in order. Importing this module makes them known to `stages`"""
from animecreator import ingest, stages
from animecreator.read import stage as read

ORDER = (ingest.STAGE, read.STAGE)
stages.STAGES.update({stage.name: stage for stage in ORDER})
