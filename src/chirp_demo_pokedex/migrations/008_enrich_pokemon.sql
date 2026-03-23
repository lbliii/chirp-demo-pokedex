-- Enriched PokéAPI fields for detail page (filled by scripts/enrich_pokemon.py)
ALTER TABLE pokemon ADD COLUMN height INTEGER;
ALTER TABLE pokemon ADD COLUMN weight INTEGER;
ALTER TABLE pokemon ADD COLUMN abilities TEXT;
ALTER TABLE pokemon ADD COLUMN base_experience INTEGER;
ALTER TABLE pokemon ADD COLUMN genus TEXT;
ALTER TABLE pokemon ADD COLUMN flavor_text TEXT;
ALTER TABLE pokemon ADD COLUMN capture_rate INTEGER;
ALTER TABLE pokemon ADD COLUMN base_happiness INTEGER;
ALTER TABLE pokemon ADD COLUMN growth_rate TEXT;
ALTER TABLE pokemon ADD COLUMN habitat TEXT;
ALTER TABLE pokemon ADD COLUMN egg_groups TEXT;
ALTER TABLE pokemon ADD COLUMN gender_rate INTEGER;
ALTER TABLE pokemon ADD COLUMN hatch_counter INTEGER;
ALTER TABLE pokemon ADD COLUMN color TEXT;
ALTER TABLE pokemon ADD COLUMN shape TEXT;
ALTER TABLE pokemon ADD COLUMN is_mythical INTEGER NOT NULL DEFAULT 0;
ALTER TABLE pokemon ADD COLUMN is_baby INTEGER NOT NULL DEFAULT 0;
ALTER TABLE pokemon ADD COLUMN evolution_chain TEXT;
