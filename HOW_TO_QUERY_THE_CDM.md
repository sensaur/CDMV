# How can I query the CDM

## Database Schemas

Throughout this course we will query a database with synthetic data in the OMOP CDM. Locally in this repo that is Postgres schema `trn` (see [`DATABASE_DEPLOYMENT.md`](DATABASE_DEPLOYMENT.md)); the original course used OHDSI-in-a-Box.

The database in OHDSI-in-a-Box contains multiple schemas, one for each data source. Schemas are analogous to directories at the operating system level, except that schemas cannot be nested. There are several reasons why one might want to use schemas.

- To allow many users to use one database without interfering with each other.
- To organise database objects into logical groups making them more manageable.
- Third-party applications can be put into separate schemas so they do not collide with the names of other objects.

Because there are several schemas present in the database, the following query (as presented later in this course) will elicit an error:

```sql
SELECT * FROM concept WHERE concept_id = 313217;
```

Instead, the query should be more explicit by referencing the schema which we intend to query, for example:

```sql
SELECT * FROM trn.concept WHERE concept_id = 313217;
```

This command queries the concept table in the `trn` schema and should not elicit the error.

> **Note:** The course / OHDSI-in-a-Box originally used schema `cmsdesynpuf100kpostgres`. Locally in this repo we use the short name `trn` (training).

In the Linux version of OHDSI-in-a-Box using SQL Workbench we can get a list of the schemas by selecting Tools > Database Explorer. On the top of the page that opens the schema names can be found in a drop down menu.

In the Windows version of OHDSI-in-a-Box the different schemas are visible by default on the left-hand side of pgAdmin 4.

## Recommended Database Schema for this Course

We recommend to use CMS DeSynPUF 100k for this course. Note that the recordings this course is based on the 2.3m Synthea or CMS DeSynPUF dataset, which are only available in OHDSIonAWS and not in OHDSI-in-a-Box.

To avoid explicitly referencing the schema in every query, a default schema can be set as described [here](https://stackoverflow.com/a/34098414).
