# Autonomous Insurance Claims Processing Agent

## 1. Project Overview

This project is a lightweight Python-based autonomous insurance claims processing agent.

It processes FNOL (First Notice of Loss) documents and produces a structured JSON output containing:

- Extracted claim fields
- Missing mandatory fields
- Inconsistent fields
- Recommended routing workflow
- Reasoning behind the routing decision

The project supports PDF and TXT input documents.

---

## 2. Problem Statement

The objective is to build an agent that can:

1. Extract key fields from FNOL documents.
2. Identify missing or inconsistent fields.
3. Classify the claim.
4. Route the claim to the correct workflow.
5. Provide a short explanation for the routing decision.

---

## 3. Features

The system performs the following tasks:

- Reads FNOL documents from PDF or TXT files.
- Extracts policy, incident, involved-party, and asset details.
- Detects missing mandatory fields.
- Detects inconsistent fields.
- Classifies the claim type.
- Applies routing rules.
- Generates final output in JSON format.

---

## 4. Fields Extracted

### 4.1 Policy Information

- Policy Number
- Policyholder Name
- Effective Dates

### 4.2 Incident Information

- Incident Date
- Incident Time
- Incident Location
- Incident Description

### 4.3 Involved Parties

- Claimant
- Third Parties
- Contact Details

### 4.4 Asset Details

- Asset Type
- Asset ID
- Estimated Damage

### 4.5 Other Mandatory Fields

- Claim Type
- Attachments
- Initial Estimate

---

## 5. Routing Rules

The following business rules are applied:

| Condition | Recommended Route |
|---|---|
| Estimated damage is less than 25,000 | Fast-track |
| Any mandatory field is missing | Manual Review |
| Description contains words like fraud, inconsistent, staged, suspicious, misleading | Investigation Flag |
| Claim type is injury | Specialist Queue |
| No special condition matched | Standard Review |

---

## 6. Routing Priority

If more than one condition is true, the system follows this priority:

1. Investigation Flag
2. Manual Review
3. Specialist Queue
4. Fast-track
5. Standard Review

Example:

If a claim has missing fields and also contains the word `staged` in the description, it will be routed to:

```text
Investigation Flag