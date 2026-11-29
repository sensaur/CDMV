# Introduction to Queries

Explains how to extract information from the CDM and Standardized Vocabularies. Recommended background reading for this section is The Book of OHDSI - Chapter 9.

Estimated time: 1 h 30 min

## SynPUF Data

### Summary

Medicare Claims Synthetic Public Use Files (SynPUF) is synthetic US Medicare insurance claims data based on patient records originating from the Centers for Medicare & Medicaid Services (CMS) that has been converted to the CDM.

Medicare is a government-based insurance programme primarily for people sixty-five years and older and for individuals with disabilities. SynPUF should not be used for research, but rather for demonstration and development purposes.

## SQL Queries

### Exercise

Mui demonstrates how to execute queries against the CDM. You can follow along on the local `trn` schema (see [`DATABASE_DEPLOYMENT.md`](DATABASE_DEPLOYMENT.md) and [`HOW_TO_QUERY_THE_CDM.md`](HOW_TO_QUERY_THE_CDM.md)) or in OHDSI-in-a-Box. Note that the queries discussed in this video can be found [here](https://github.com/OHDSI/Tutorial-CDM/tree/master/materials/sql). We suggest you try to come up with these queries by yourself as much as possible.

This activity only covers Exercise 1 - Finding Warfarin. For the remaining exercises you may refer to this presentation (slide number 136) [here](https://www.ohdsi.org/wp-content/uploads/2018/10/20181010-OHDSI-Vocabulary-CDM-Tutorial.pdf).

We recommend you spend considerable time querying the local `trn` schema (or OHDSI-in-a-Box) to try different CDM queries. To help you with that, EHDEN is building a Query Library tool in close collaboration with OHDSI that contains the most common and useful queries.

## Query Library

You can specify the Database Management System in the configurations to show the queries in your SQL dialect. A preview of the Query Library can be found [here](https://data.ohdsi.org/QueryLibrary/).

Should you like to see certain queries added to the tool or have other suggestions to improve it, please create a GitHub issue [here](https://github.com/EHDEN/QueryLibrary/issues).
