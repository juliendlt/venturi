"""Ports : interfaces entre le code métier et les systèmes externes (ADR 0013).

Un port ne dépend d'aucune technologie (ni Spark, ni réseau, ni base de données) :
ses implémentations sont dans `venturi.adapters` et sont choisies par la config.
"""
