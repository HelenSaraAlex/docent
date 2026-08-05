---
name: testhandler-srs
description: Load this skill when configuring, deploying, or troubleshooting a .NET Minimal API application for dynamic banking API response simulation with conditional logic and role-based access control.
domain: testhandler-srs
type: knowledge
source_document: 8f36d2d05c21
version: 1
---

# Test Handler & Response Simulator

## Domain Overview

The Test Handler & Response Simulator is a .NET Minimal API application that enables dynamic configuration and simulation of banking API responses without code changes or service restarts (§ 1 > 1.1). The system eliminates rigid testing environments that require direct database access, hardcoded modifications, or service restarts by allowing users to map bank codes, product codes, and action methods to response templates with conditional logic (§ 2 > 2.1). The application serves responses dynamically via a URL pattern `{BaseURL}/{bankCode}/{productCode}/{enquiryType}`, extracting conditions from request bodies and applying placeholder replacement to templates before returning formatted responses (§ 3 > 3.4).

## Key Concepts

**Test Handler & Response Simulator**: A .NET Minimal API application that allows users to dynamically configure and simulate banking API responses based on bank codes, product codes, and conditional logic without requiring code changes or service restarts (§ 1 > 1.1).

**Conditional Logic Mapping**: A mechanism to map specific input values (such as Account Number) to specific response templates, enabling different responses based on request conditions (§ 2 > 2.2).

**Placeholder Replacement**: The process of identifying patterns like `{{VariableName}}` in templates and replacing them with values extracted from the request body or generated values (§ 6 > 6.2).

**Role-Based Access Control (RBAC)**: A security model that restricts system access and functionality based on assigned user roles such as Super Admin, Vertical Head, and Tester (§ 7 > 7.2).

**Vertical Segregation**: An organizational structure that prevents cross-team interference by restricting access to products and templates based on vertical assignment (§ 7 > 7.1).

**Template Versioning**: A system for tracking changes to response templates with the ability to switch between versions and rollback to previous versions if needed (§ 7 > 7.4).

## Terminology

| Term | Definition |
|------|------------|
| Bank Code | A unique identifier for a bank entity (§ 3 > 3.2) |
| Product Code | A unique identifier for a product associated with a bank (§ 3 > 3.2) |
| Enquiry Type | The specific action method being requested in the dynamic URL (§ 3 > 3.4) |
| Action Methods | The type of enquiry being performed, such as GetAccounts, Transfer, or CheckBalance (§ 5 > ActionMethods) |
| Response Template | A stored response structure in JSON or XML format that contains placeholders and can be mapped to specific conditions (§ 3 > 3.2) |
| Mapping Rules | Conditional statements that determine which template should be returned based on input values (§ 3 > 3.3) |
| Super Admin | A user role with full access to manage all banks, products, verticals, and users (§ 7 > 7.2) |
| Vertical Head | A user role that can manage only assigned products and templates within their vertical (§ 7 > 7.2) |

## Workflows

**Dynamic Template Serving**:
1. Parse incoming request to the dynamic URL `{BaseURL}/{bankCode}/{productCode}/{enquiryType}` (§ 3 > 3.4)
2. Extract conditional values from the request body (e.g., Account Number) (§ 3 > 3.4)
3. Fetch the mapped template from the database based on bank code, product code, and mapping rules (§ 3 > 3.4)
4. Search the template for patterns like `{{VariableName}}` (§ 6 > 6.2)
5. Replace placeholders with values extracted from the request body or generated values (§ 6 > 6.2)
6. Return the response in the specified format (Content-Type: application/json or application/xml) (§ 3 > 3.4)

**Configuration Dashboard Operations**:
1. Users must login with credentials (§ 3 > 3.1)
2. Super Admins add Banks with unique Bank Codes (§ 3 > 3.2)
3. Users add Products associated with Banks, identified by Product Codes (§ 3 > 3.2)
4. Users define Action Methods (e.g., GetAccount, Transfer, CheckBalance) (§ 3 > 3.3)
5. Users upload/input response templates in XML or JSON format (§ 3 > 3.3)
6. Users define Mapping Rules with conditional logic (§ 3 > 3.3)
7. Users edit existing templates to reflect bank-side changes (§ 3 > 3.3)

## Constraints & Validation Rules

**Authentication & Authorization**:
- Users must login to access the configuration dashboard (§ 3 > 3.1)
- The system shall support authentication to ensure only authorized personnel can modify templates (§ 3 > 3.1)
- Secure the dashboard and API management via JSON Web Tokens (JWT) (§ 7 > 7.3)
- Every request to the configuration UI must be authenticated and authorized based on the user's role and Vertical ID (§ 7 > 7.3)

**Bank & Product Management**:
- User shall be able to add a Bank with a unique Bank Code (§ 3 > 3.2)
- User shall be able to add Products associated with a Bank, identified by a Product Code (§ 3 > 3.2)

**Template & Mapping Configuration**:
- User shall define Action Methods (e.g., GetAccount, Transfer, CheckBalance) (§ 3 > 3.3)
- User shall upload/input response templates in XML or JSON format (§ 3 > 3.3)
- User shall be able to Edit existing templates to reflect bank-side changes (§ 3 > 3.3)
- User shall define Mapping Rules with conditional logic (§ 3 > 3.3)

**Dynamic URL & Response Handling**:
- The system must listen on a dynamic URL: `{BaseURL}/{bankCode}/{productCode}/{enquiryType}` (§ 3 > 3.4)
- The system must parse the request body to identify the conditional value (e.g., Account Number) (§ 3 > 3.4)
- The system must fetch the mapped template from the DB and replace placeholders with dynamic or user-provided values (§ 3 > 3.4)
- The system must return the response in the specified format (Content-Type: application/json or application/xml) (§ 3 > 3.4)
- Proper error handling if a Bank Code or Product Code is not found (Return 404) (§ 4)

**Logging**:
- Integrate Serilog to log all incoming requests, identified templates, and any errors during placeholder replacement (§ 3 > 3.5)

**Access Control**:
- Users can access only their vertical's products. When a Vertical Head logs in, only their mapped products are visible (§ 7 > 7.1)

**Performance**:
- The simulator should process and return a response with minimal latency (§ 4)

**Architecture**:
- Use Minimal API for a lightweight and easy-to-update codebase (§ 4)

**User Interface**:
- The template editor should support syntax highlighting for JSON/XML (§ 4)

## Examples

**Conditional Mapping Examples**:
- If AccountNumber == 1 → Return Negative_Template (§ 3 > 3.3)
- If AccountNumber == 2 → Return Positive_Template (§ 3 > 3.3)

**API Endpoint**:
- `POST /api/simulator/{bankCode}/{productCode}/{enquiryType}` (§ 6 > 6.1)

## Best Practices

- Leverage Minimal API architecture for lightweight, maintainable code (§ 4)
- Implement comprehensive placeholder replacement patterns to enable flexible template design (§ 6 > 6.2)
- Use Serilog for structured logging of all request flows, template selections, and error states (§ 3 > 3.5)
- Enforce JWT-based authentication on all configuration dashboard endpoints (§ 7 > 7.3)
- Restrict vertical-specific product visibility at the dashboard layer to prevent cross-team data leakage (§ 7 > 7.1)
- Maintain template versions to enable rollback and change tracking (§ 7 > 7.4)
- Return appropriate HTTP status codes (404 for missing Bank/Product Code) to signal state clarity (§ 4)

## Common Mistakes

**Testing Environment Inflexibility**: Avoid rigid testing environments that require developers or testers to access the database directly to update records, modify hardcoded values within source code, or restart services to apply changes, as this leads to inefficiency and slow testing cycles (§ 2 > 2.1).

**Cross-Vertical Data Access**: Ensure Vertical Heads cannot view or modify other vertical data to prevent cross-team interference (§ 7 > 7.1). Validate role-to-vertical mappings on every configuration request.

## References

- Section 3 > 3.4: Dynamic URL Handling & Template Resolution
- Section 6 > 6.2: Placeholder Replacement Mechanism
- Section 7 > 7.1–7.4: Security, Vertical Segregation, JWT, and Versioning
- Section 4: Non-Functional Requirements (Performance, Architecture, UI)
