"""
Scrapers Package
Contains all event scraping modules for different fight sources
"""

from .ufc_scraper import scrape_ufc, scrape_ufc_events
from .ufc_wikipedia import scrape_ufc_wikipedia
from .boxing_scraper import scrape_boxing, scrape_boxing_events

__all__ = ['scrape_ufc', 'scrape_ufc_events', 'scrape_ufc_wikipedia', 'scrape_boxing', 'scrape_boxing_events']
