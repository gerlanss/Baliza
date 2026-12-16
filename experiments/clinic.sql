CREATE TABLE tutors (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL
);

CREATE TABLE pets (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL,
    tutor_id INTEGER NOT NULL REFERENCES tutors(id)
);

CREATE TABLE visits (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL,
    pet_id INTEGER NOT NULL
);
