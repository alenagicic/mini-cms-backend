🌐 ThisSociety Backend API

A serverless backend API built on AWS, designed to support a mini Content Management System (CMS). This project serves as a showcase of my knowledge in cloud-native application development, API design, and serverless architecture.

✨ Core Functionality

This API provides the backend services for a content platform, offering a comprehensive set of features for user-generated content and interaction:

Article Management: Users can create, read, update, and delete their own articles.

Article Search: Articles can be searched and retrieved by various criteria, including tags and author.

Comments and Engagement: The API supports a commenting system, allowing users to post comments on articles.

User Notifications: When a user's content is commented on, a notification is created and can be read through the API.

User Authentication: The API provides secure signin and signout functionality, managed through cookie-based authentication over HTTPS.

Image Uploads: It includes a secure mechanism for handling image uploads to an S3 bucket via presigned URLs.

💻 Technologies Used

This project leverages the following AWS services and technologies to build a scalable and resilient serverless application:

AWS SAM (Serverless Application Model): For defining and deploying the entire application stack as a single unit.

AWS Lambda: The core compute service for running the backend logic.

AWS API Gateway: Manages all API endpoints, including CORS and API key authentication.

AWS DynamoDB: The NoSQL database used for storing articles, comments, and user accounts. Global Secondary Indexes (GSIs) are used to enable flexible data access patterns, such as searching by author and tags.

AWS S3: Used as a secure storage solution for uploaded images.

AWS IAM: Manages permissions, ensuring that each component has only the necessary access to other resources.
